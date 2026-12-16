
#property copyright "Deriv Trading Platform"
#property version   "1.09"
#property description "Deriv MT5 Multi-Timeframe Market Data Bridge"

#include <Trade/Trade.mqh>

CTrade trade;

input string BackendURL = "http://127.0.0.1:8000";
input int CandleCount = 100;
input ulong MagicNumber = 20261205;
input int MaxDeviationPoints = 20;
input bool EnableTradeExecution = false;
input int HistorySyncIntervalSeconds = 30;
input int HistorySyncOverlapSeconds = 300;

ENUM_TIMEFRAMES timeframes[5] =
{
   PERIOD_M1,
   PERIOD_M5,
   PERIOD_M15,
   PERIOD_H1,
   PERIOD_H4
};

string timeframeNames[5] =
{
   "M1",
   "M5",
   "M15",
   "H1",
   "H4"
};

datetime lastCandleTimes[5];
datetime lastObservedServerDayStart = 0;
datetime lastHistorySyncTime = 0;

// Format datetime as ISO timestamp
string FormatTimestamp(datetime value)
{
   MqlDateTime timeStruct;
   TimeToStruct(value, timeStruct);

   return StringFormat(
      "%04d-%02d-%02dT%02d:%02d:%02d",
      timeStruct.year,
      timeStruct.mon,
      timeStruct.day,
      timeStruct.hour,
      timeStruct.min,
      timeStruct.sec
   );
}

// Send latest market tick
void SendMarketTick()
{
   MqlTick tick;

   if(!SymbolInfoTick(_Symbol, tick))
   {
      Print("Failed to retrieve market tick: ", GetLastError());
      return;
   }

   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"bid\":%.8f,\"ask\":%.8f,\"last\":%.8f,\"timestamp\":\"%s\"}",
      _Symbol,
      tick.bid,
      tick.ask,
      tick.last,
      FormatTimestamp(tick.time)
   );

   char data[];
   char result[];

   string headers = "Content-Type: application/json\r\n";
   string responseHeaders;

   StringToCharArray(payload, data, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(data, ArraySize(data) - 1);

   ResetLastError();

   int status = WebRequest(
      "POST",
      BackendURL + "/market/tick",
      headers,
      5000,
      data,
      result,
      responseHeaders
   );

   if(status == -1)
   {
      Print("Tick transmission failed: ", GetLastError());
      return;
   }

   if(status != 200)
   {
      Print("Tick rejected. HTTP: ", status);
      Print(CharArrayToString(result));
      return;
   }

   Print(
      "Market tick sent: ",
      _Symbol,
      " | Bid: ",
      tick.bid,
      " | Ask: ",
      tick.ask
   );
}


// Return the beginning of the current MT5 server day.
datetime GetServerDayStart()
{
   MqlDateTime day;
   TimeToStruct(TimeCurrent(), day);
   day.hour = 0;
   day.min = 0;
   day.sec = 0;
   return StructToTime(day);
}

// Check whether a position ID has already been counted.
bool PositionIdExists(ulong &positionIds[], ulong positionId)
{
   for(int i = 0; i < ArraySize(positionIds); i++)
   {
      if(positionIds[i] == positionId)
         return true;
   }
   return false;
}

// Build a persistent, account-specific daily equity baseline key.
string GetDailyEquityBaselineKey()
{
   string server = AccountInfoString(ACCOUNT_SERVER);
   ulong serverHash = 5381;

   for(int i = 0; i < StringLen(server); i++)
   {
      serverHash = (serverHash * 33 + (ulong)StringGetCharacter(server, i))
                   % 2147483647;
   }

   MqlDateTime day;
   TimeToStruct(TimeCurrent(), day);

   return StringFormat(
      "DTP_EQ_%I64d_%I64u_%04d%02d%02d",
      AccountInfoInteger(ACCOUNT_LOGIN),
      serverHash,
      day.year,
      day.mon,
      day.day
   );
}

// Retrieve today's saved baseline, or capture it after an observed server-day transition.


// Snapshot of a historical trade deal used for deterministic recovery.
struct RecoveryDealRecord
{
   ulong ticket;
   ulong positionId;
   long timeMsc;
   long dealType;
   long entry;
   string symbol;
   double volume;
   double price;
};

// Reconstructed state of one hedging position at the day boundary.
struct RecoveryPositionState
{
   ulong positionId;
   string symbol;
   long positionType;
   double volume;
   double weightedOpenPrice;
};

// Sort copied deals oldest-first, using ticket as a tie-breaker.
void SortRecoveryDealsChronologically(RecoveryDealRecord &deals[])
{
   int total = ArraySize(deals);

   for(int i = 1; i < total; i++)
   {
      RecoveryDealRecord current = deals[i];
      int j = i - 1;

      while(j >= 0 &&
            (deals[j].timeMsc > current.timeMsc ||
             (deals[j].timeMsc == current.timeMsc &&
              deals[j].ticket > current.ticket)))
      {
         deals[j + 1] = deals[j];
         j--;
      }

      deals[j + 1] = current;
   }
}


// Find a reconstructed position by its MT5 position identifier.
int FindRecoveryPositionState(
   RecoveryPositionState &states[],
   ulong positionId
)
{
   for(int i = 0; i < ArraySize(states); i++)
   {
      if(states[i].positionId == positionId)
         return i;
   }

   return -1;
}

// Apply one chronological deal to the position state.
bool ApplyRecoveryDealToPositionStates(
   RecoveryPositionState &states[],
   RecoveryDealRecord &deal
)
{
   if(deal.positionId == 0 ||
      deal.volume <= 0.0 ||
      deal.price <= 0.0 ||
      !MathIsValidNumber(deal.volume) ||
      !MathIsValidNumber(deal.price))
      return false;

   // Reversals require separate accounting and are rejected safely.
   if(deal.entry == DEAL_ENTRY_INOUT)
   {
      Print("Historical recovery blocked: position reversal found. Position: ", deal.positionId);
      return false;
   }

   int index = FindRecoveryPositionState(states, deal.positionId);

   // Opening or increasing a position.
   if(deal.entry == DEAL_ENTRY_IN)
   {
      if(deal.dealType != DEAL_TYPE_BUY &&
         deal.dealType != DEAL_TYPE_SELL)
         return false;

      long incomingType =
         (deal.dealType == DEAL_TYPE_BUY) ?
         POSITION_TYPE_BUY : POSITION_TYPE_SELL;

      if(index < 0)
      {
         int oldSize = ArraySize(states);

         if(ArrayResize(states, oldSize + 1) != oldSize + 1)
            return false;

         index = oldSize;
         states[index].positionId = deal.positionId;
         states[index].symbol = deal.symbol;
         states[index].positionType = incomingType;
         states[index].volume = 0.0;
         states[index].weightedOpenPrice = 0.0;
      }

      if(states[index].symbol != deal.symbol ||
         states[index].positionType != incomingType)
      {
         Print("Historical recovery blocked: inconsistent position direction or symbol. Position: ", deal.positionId);
         return false;
      }

      double newVolume = states[index].volume + deal.volume;

      if(newVolume <= 0.0 || !MathIsValidNumber(newVolume))
         return false;

      states[index].weightedOpenPrice =
         ((states[index].weightedOpenPrice * states[index].volume) +
          (deal.price * deal.volume)) / newVolume;

      states[index].volume = newVolume;

      return MathIsValidNumber(states[index].weightedOpenPrice);
   }

   // Closing or partially closing a position.
   if(deal.entry == DEAL_ENTRY_OUT ||
      deal.entry == DEAL_ENTRY_OUT_BY)
   {
      if(index < 0 || states[index].volume <= 0.0)
      {
         Print("Historical recovery blocked: closing deal has no matching open position. Position: ", deal.positionId);
         return false;
      }

      if(states[index].symbol != deal.symbol)
         return false;

      long closingType =
         (states[index].positionType == POSITION_TYPE_BUY) ?
         DEAL_TYPE_SELL : DEAL_TYPE_BUY;

      if(deal.dealType != closingType)
      {
         Print("Historical recovery blocked: closing deal direction is inconsistent. Position: ", deal.positionId);
         return false;
      }

      double remaining = states[index].volume - deal.volume;
      double tolerance = 0.00000001;

      if(remaining < -tolerance)
      {
         Print("Historical recovery blocked: closing volume exceeds reconstructed position volume. Position: ", deal.positionId);
         return false;
      }

      states[index].volume =
         (MathAbs(remaining) <= tolerance) ? 0.0 : remaining;

      if(states[index].volume == 0.0)
         states[index].weightedOpenPrice = 0.0;

      return true;
   }

   Print("Historical recovery blocked: unsupported deal entry type. Position: ", deal.positionId);
   return false;
}


// Reconstruct all positions immediately before the server-day boundary.
// The caller must reselect its required history after this function returns.
bool BuildRecoveryPositionsAtDayStart(
   datetime dayStart,
   datetime now,
   RecoveryPositionState &states[]
)
{
   ArrayResize(states, 0);

   if(dayStart <= 0 || now < dayStart)
   {
      Print("Historical recovery blocked: invalid recovery time range.");
      return false;
   }

   if(!HistorySelect(0, now))
   {
      Print("Historical recovery blocked: unable to load complete available deal history. Error: ", GetLastError());
      return false;
   }

   RecoveryDealRecord deals[];
   int totalDeals = HistoryDealsTotal();

   for(int i = 0; i < totalDeals; i++)
   {
      ulong ticket = HistoryDealGetTicket(i);

      if(ticket == 0)
      {
         Print("Historical recovery blocked: unable to read a deal ticket.");
         return false;
      }

      long dealType = HistoryDealGetInteger(ticket, DEAL_TYPE);

      // Ignore balance, credit, commission-only and other non-trading deals.
      if(dealType != DEAL_TYPE_BUY && dealType != DEAL_TYPE_SELL)
         continue;

      long timeMsc = HistoryDealGetInteger(ticket, DEAL_TIME_MSC);

      if(timeMsc <= 0)
      {
         Print("Historical recovery blocked: trading deal has no valid millisecond timestamp. Ticket: ", ticket);
         return false;
      }

      // Only deals strictly before midnight determine the opening position state.
      if(timeMsc >= (long)dayStart * 1000)
         continue;

      ulong positionId =
         (ulong)HistoryDealGetInteger(ticket, DEAL_POSITION_ID);

      long entry = HistoryDealGetInteger(ticket, DEAL_ENTRY);
      double volume = HistoryDealGetDouble(ticket, DEAL_VOLUME);
      double price = HistoryDealGetDouble(ticket, DEAL_PRICE);
      string symbol = HistoryDealGetString(ticket, DEAL_SYMBOL);

      if(positionId == 0 || symbol == "" ||
         volume <= 0.0 || price <= 0.0 ||
         !MathIsValidNumber(volume) ||
         !MathIsValidNumber(price))
      {
         Print("Historical recovery blocked: invalid trading deal data. Ticket: ", ticket);
         return false;
      }

      int oldSize = ArraySize(deals);

      if(ArrayResize(deals, oldSize + 1) != oldSize + 1)
      {
         Print("Historical recovery blocked: deal-history allocation failed.");
         return false;
      }

      deals[oldSize].ticket = ticket;
      deals[oldSize].positionId = positionId;
      deals[oldSize].timeMsc = timeMsc;
      deals[oldSize].dealType = dealType;
      deals[oldSize].entry = entry;
      deals[oldSize].symbol = symbol;
      deals[oldSize].volume = volume;
      deals[oldSize].price = price;
   }

   SortRecoveryDealsChronologically(deals);

   for(int i = 0; i < ArraySize(deals); i++)
   {
      if(!ApplyRecoveryDealToPositionStates(states, deals[i]))
      {
         Print("Historical recovery blocked: could not reconstruct position history. Position: ", deals[i].positionId);
         return false;
      }
   }

   Print(
      "Historical position reconstruction completed. Deals before midnight: ",
      ArraySize(deals),
      " | Position IDs reconstructed: ",
      ArraySize(states)
   );

   return true;
}


// Retrieve a trustworthy quote immediately before the server-day boundary.
bool GetRecoveryBoundaryQuote(
   string symbol,
   datetime dayStart,
   MqlTick &boundaryTick
)
{
   if(!SymbolSelect(symbol, true))
      return false;

   MqlTick ticks[];

   ulong boundaryMsc = (ulong)dayStart * 1000;
   ulong fromMsc = boundaryMsc - 60000;

   ResetLastError();

   int copied = CopyTicksRange(
      symbol,
      ticks,
      COPY_TICKS_INFO,
      fromMsc,
      boundaryMsc
   );

   if(copied <= 0)
   {
      Print("Historical recovery blocked: no boundary ticks for ", symbol,
            ". Error: ", GetLastError());
      return false;
   }

   // Select the newest valid tick at or before midnight.
   bool found = false;

   for(int i = copied - 1; i >= 0; i--)
   {
      if(ticks[i].time_msc <= 0 ||
         (ulong)ticks[i].time_msc > boundaryMsc)
         continue;

      if(ticks[i].bid <= 0.0 ||
         ticks[i].ask <= 0.0 ||
         !MathIsValidNumber(ticks[i].bid) ||
         !MathIsValidNumber(ticks[i].ask))
         continue;

      boundaryTick = ticks[i];
      found = true;
      break;
   }

   if(!found)
   {
      Print("Historical recovery blocked: no valid bid/ask quote at the boundary for ", symbol);
      return false;
   }

   long quoteAgeMsc = (long)boundaryMsc - boundaryTick.time_msc;

   if(quoteAgeMsc < 0 || quoteAgeMsc > 60000)
   {
      Print("Historical recovery blocked: boundary quote is stale for ", symbol,
            ". Age in milliseconds: ", quoteAgeMsc);
      return false;
   }

   return true;
}

// Calculate the price-based floating P/L of one reconstructed position.
bool CalculateRecoveryPositionFloatingProfit(
   RecoveryPositionState &position,
   datetime dayStart,
   double &floatingProfit
)
{
   floatingProfit = 0.0;

   if(position.volume <= 0.0)
      return true;

   if(position.positionType != POSITION_TYPE_BUY &&
      position.positionType != POSITION_TYPE_SELL)
      return false;

   if(!MathIsValidNumber(position.volume) ||
      !MathIsValidNumber(position.weightedOpenPrice) ||
      position.weightedOpenPrice <= 0.0)
      return false;

   // Do not use current conversion rates to estimate historical P/L.
   string profitCurrency =
      SymbolInfoString(position.symbol, SYMBOL_CURRENCY_PROFIT);

   string accountCurrency =
      AccountInfoString(ACCOUNT_CURRENCY);

   if(profitCurrency == "" ||
      accountCurrency == "" ||
      profitCurrency != accountCurrency)
   {
      Print("Historical recovery blocked: profit currency differs from account currency for ",
            position.symbol,
            ". Profit currency: ", profitCurrency,
            " | Account currency: ", accountCurrency);
      return false;
   }

   if(!IsRecoverySwapTreatmentVerified(position.symbol))
      return false;

   MqlTick boundaryTick;

   if(!GetRecoveryBoundaryQuote(
      position.symbol,
      dayStart,
      boundaryTick
   ))
      return false;

   ENUM_ORDER_TYPE orderType =
      (position.positionType == POSITION_TYPE_BUY) ?
      ORDER_TYPE_BUY : ORDER_TYPE_SELL;

   // A long position closes at Bid; a short position closes at Ask.
   double closePrice =
      (position.positionType == POSITION_TYPE_BUY) ?
      boundaryTick.bid : boundaryTick.ask;

   ResetLastError();

   if(!OrderCalcProfit(
      orderType,
      position.symbol,
      position.volume,
      position.weightedOpenPrice,
      closePrice,
      floatingProfit
   ))
   {
      Print("Historical recovery blocked: OrderCalcProfit failed for ",
            position.symbol,
            ". Error: ", GetLastError());
      return false;
   }

   if(!MathIsValidNumber(floatingProfit))
   {
      Print("Historical recovery blocked: calculated floating P/L is invalid for ",
            position.symbol);
      return false;
   }

   Print(
      "Reconstructed overnight position: ",
      position.symbol,
      " | Position ID: ", position.positionId,
      " | Volume: ", position.volume,
      " | Entry: ", position.weightedOpenPrice,
      " | Boundary close price: ", closePrice,
      " | Floating P/L: ", floatingProfit
   );

   return true;
}


// Validate reconstructed deal history against MT5's actual open positions.
bool ValidateRecoveryHistoryAgainstCurrentPositions(datetime now)
{
   if(!HistorySelect(0, now))
   {
      Print("Historical recovery blocked: unable to load history for position validation.");
      return false;
   }

   RecoveryDealRecord deals[];
   RecoveryPositionState states[];

   int totalDeals = HistoryDealsTotal();

   for(int i = 0; i < totalDeals; i++)
   {
      ulong ticket = HistoryDealGetTicket(i);

      if(ticket == 0)
         return false;

      long dealType = HistoryDealGetInteger(ticket, DEAL_TYPE);

      if(dealType != DEAL_TYPE_BUY && dealType != DEAL_TYPE_SELL)
         continue;

      long timeMsc = HistoryDealGetInteger(ticket, DEAL_TIME_MSC);

      if(timeMsc <= 0 || timeMsc > (long)now * 1000)
         return false;

      ulong positionId =
         (ulong)HistoryDealGetInteger(ticket, DEAL_POSITION_ID);

      double volume = HistoryDealGetDouble(ticket, DEAL_VOLUME);
      double price = HistoryDealGetDouble(ticket, DEAL_PRICE);
      string symbol = HistoryDealGetString(ticket, DEAL_SYMBOL);

      if(positionId == 0 || symbol == "" ||
         volume <= 0.0 || price <= 0.0 ||
         !MathIsValidNumber(volume) ||
         !MathIsValidNumber(price))
         return false;

      int oldSize = ArraySize(deals);

      if(ArrayResize(deals, oldSize + 1) != oldSize + 1)
         return false;

      deals[oldSize].ticket = ticket;
      deals[oldSize].positionId = positionId;
      deals[oldSize].timeMsc = timeMsc;
      deals[oldSize].dealType = dealType;
      deals[oldSize].entry =
         HistoryDealGetInteger(ticket, DEAL_ENTRY);
      deals[oldSize].symbol = symbol;
      deals[oldSize].volume = volume;
      deals[oldSize].price = price;
   }

   SortRecoveryDealsChronologically(deals);

   for(int i = 0; i < ArraySize(deals); i++)
   {
      if(!ApplyRecoveryDealToPositionStates(states, deals[i]))
      {
         Print("Historical recovery blocked: full-history position replay failed.");
         return false;
      }
   }

   int matchedPositions = 0;

   for(int i = 0; i < ArraySize(states); i++)
   {
      if(states[i].volume <= 0.0)
         continue;

      bool matched = false;

      for(int j = 0; j < PositionsTotal(); j++)
      {
         ulong positionTicket = PositionGetTicket(j);

         if(positionTicket == 0)
            return false;

         ulong actualId =
            (ulong)PositionGetInteger(POSITION_IDENTIFIER);

         if(actualId != states[i].positionId)
            continue;

         string actualSymbol =
            PositionGetString(POSITION_SYMBOL);

         long actualType =
            PositionGetInteger(POSITION_TYPE);

         double actualVolume =
            PositionGetDouble(POSITION_VOLUME);

         double actualOpenPrice =
            PositionGetDouble(POSITION_PRICE_OPEN);

         double volumeStep = SymbolInfoDouble(actualSymbol, SYMBOL_VOLUME_STEP);
         double tickSize = SymbolInfoDouble(actualSymbol, SYMBOL_TRADE_TICK_SIZE);

         if(actualSymbol != states[i].symbol ||
            actualType != states[i].positionType ||
            volumeStep <= 0.0 || tickSize <= 0.0 ||
            MathAbs(actualVolume - states[i].volume) > volumeStep * 0.51 ||
            MathAbs(actualOpenPrice - states[i].weightedOpenPrice) > tickSize * 1.51)
         {
            Print("Historical recovery blocked: reconstructed position differs from MT5 position. Position: ",
                  states[i].positionId);
            return false;
         }

         matched = true;
         matchedPositions++;
         break;
      }

      if(!matched)
      {
         Print("Historical recovery blocked: reconstructed open position is missing from MT5. Position: ",
               states[i].positionId);
         return false;
      }
   }

   if(matchedPositions != PositionsTotal())
   {
      Print("Historical recovery blocked: MT5 has open positions not represented in reconstructed history.");
      return false;
   }

   Print("Historical recovery position validation passed. Matched positions: ",
         matchedPositions);

   return true;
}

// Add a position ID to an array only if it is not already present.
bool AddUniqueRecoveryPositionId(ulong &ids[], ulong positionId)
{
   if(positionId == 0)
      return true;

   for(int i = 0; i < ArraySize(ids); i++)
   {
      if(ids[i] == positionId)
         return true;
   }

   int oldSize = ArraySize(ids);
   int newSize = ArrayResize(ids, oldSize + 1);

   if(newSize != oldSize + 1)
      return false;

   ids[newSize - 1] = positionId;
   return true;
}

bool RecoveryPositionIdExists(ulong &ids[], ulong positionId)
{
   for(int i = 0; i < ArraySize(ids); i++)
   {
      if(ids[i] == positionId)
         return true;
   }

   return false;
}


// Verify that overnight swap cannot change the reconstructed equity.
bool IsRecoverySwapTreatmentVerified(string symbol)
{
   if(!SymbolSelect(symbol, true))
   {
      Print("Historical recovery blocked: unable to select symbol ", symbol);
      return false;
   }

   long swapMode = -1;
   double swapLong = 0.0;
   double swapShort = 0.0;

   if(!SymbolInfoInteger(symbol, SYMBOL_SWAP_MODE, swapMode) ||
      !SymbolInfoDouble(symbol, SYMBOL_SWAP_LONG, swapLong) ||
      !SymbolInfoDouble(symbol, SYMBOL_SWAP_SHORT, swapShort))
   {
      Print("Historical recovery blocked: unable to read swap specification for ", symbol);
      return false;
   }

   bool swapsDisabled =
      swapMode == SYMBOL_SWAP_MODE_DISABLED;

   bool zeroPointSwaps =
      swapMode == SYMBOL_SWAP_MODE_POINTS &&
      MathAbs(swapLong) <= 0.0000000001 &&
      MathAbs(swapShort) <= 0.0000000001;

   if(!swapsDisabled && !zeroPointSwaps)
   {
      Print(
         "Historical recovery blocked: swap treatment is not verified for ",
         symbol,
         " | Mode: ", swapMode,
         " | Long: ", swapLong,
         " | Short: ", swapShort
      );
      return false;
   }

   Print(
      "Overnight swap verified: ", symbol,
      " | Mode: ", swapMode,
      " | Long: ", swapLong,
      " | Short: ", swapShort
   );

   return true;
}


// Verify swap treatment for every symbol found in a position's history.
// Detect positions that crossed server midnight.
bool CheckOvernightPositions(
   datetime dayStart,
   datetime now,
   bool &hasOvernightPosition
)
{
   hasOvernightPosition = false;

   if(!HistorySelect(0, LONG_MAX))
   {
      Print("Historical recovery blocked: unable to inspect deal history. Error: ", GetLastError());
      return false;
   }

   ulong beforeDayIds[];
   ulong todayPositionIds[];
   ulong todayOpenedIds[];
   ulong todayClosedIds[];

   int totalDeals = HistoryDealsTotal();

   for(int i = 0; i < totalDeals; i++)
   {
      ulong ticket = HistoryDealGetTicket(i);

      if(ticket == 0)
      {
         Print("Historical recovery blocked: unable to read a history deal.");
         return false;
      }

      datetime dealTime =
         (datetime)HistoryDealGetInteger(ticket, DEAL_TIME);

      ulong positionId =
         (ulong)HistoryDealGetInteger(ticket, DEAL_POSITION_ID);

      if(positionId == 0)
         continue;

      if(dealTime < dayStart)
      {
         if(!AddUniqueRecoveryPositionId(beforeDayIds, positionId))
         {
            Print("Historical recovery blocked: position history allocation failed.");
            return false;
         }
      }
      else
      {
         if(!AddUniqueRecoveryPositionId(todayPositionIds, positionId))
         {
            Print("Historical recovery blocked: position history allocation failed.");
            return false;
         }

         long entry =
            HistoryDealGetInteger(ticket, DEAL_ENTRY);

         if(entry == DEAL_ENTRY_IN ||
            entry == DEAL_ENTRY_INOUT)
         {
            if(!AddUniqueRecoveryPositionId(todayOpenedIds, positionId))
            {
               Print("Historical recovery blocked: position history allocation failed.");
               return false;
            }
         }

         if(entry == DEAL_ENTRY_OUT ||
            entry == DEAL_ENTRY_OUT_BY ||
            entry == DEAL_ENTRY_INOUT)
         {
            if(!AddUniqueRecoveryPositionId(todayClosedIds, positionId))
            {
               Print("Historical recovery blocked: position history allocation failed.");
               return false;
            }
         }
      }
   }

   // A position with activity before and after midnight crossed midnight.
   for(int i = 0; i < ArraySize(todayPositionIds); i++)
   {
      if(RecoveryPositionIdExists(beforeDayIds, todayPositionIds[i]))
      {
         hasOvernightPosition = true;
         Print("Historical recovery blocked: a position has activity on both sides of midnight.");
         return true;
      }
   }

   // A position closed today without an opening deal today may be overnight.
   for(int i = 0; i < ArraySize(todayClosedIds); i++)
   {
      if(!RecoveryPositionIdExists(todayOpenedIds, todayClosedIds[i]))
      {
         hasOvernightPosition = true;
         Print("Historical recovery blocked: a position closed today without a verified opening deal today.");
         return true;
      }
   }

   // Check positions that are still open.
   int totalPositions = PositionsTotal();

   for(int i = 0; i < totalPositions; i++)
   {
      ulong ticket = PositionGetTicket(i);

      if(ticket == 0)
      {
         Print("Historical recovery blocked: unable to inspect an open position.");
         return false;
      }

      datetime positionTime =
         (datetime)PositionGetInteger(POSITION_TIME);

      if(positionTime < dayStart)
      {
         hasOvernightPosition = true;
         Print("Historical recovery blocked: an open position predates today's server midnight.");
         return true;
      }
   }

   return true;
}

// Reconstruct opening equity only when no position crossed midnight.
bool CalculateOvernightFloatingProfitAtDayStart(
   datetime dayStart,
   datetime now,
   double &totalFloatingProfit
)
{
   totalFloatingProfit = 0.0;

   RecoveryPositionState states[];

   if(!BuildRecoveryPositionsAtDayStart(dayStart, now, states))
      return false;

   if(!ValidateRecoveryHistoryAgainstCurrentPositions(now))
      return false;

   int overnightPositions = 0;

   for(int i = 0; i < ArraySize(states); i++)
   {
      if(states[i].volume <= 0.0)
         continue;

      double positionFloatingProfit = 0.0;

      if(!CalculateRecoveryPositionFloatingProfit(
         states[i],
         dayStart,
         positionFloatingProfit
      ))
      {
         Print(
            "Historical recovery blocked: unable to calculate midnight floating P/L. Position: ",
            states[i].positionId
         );
         return false;
      }

      totalFloatingProfit += positionFloatingProfit;

      if(!MathIsValidNumber(totalFloatingProfit))
      {
         Print("Historical recovery blocked: accumulated overnight floating P/L is invalid.");
         return false;
      }

      overnightPositions++;
   }

   Print(
      "Overnight position reconstruction completed. Positions at midnight: ",
      overnightPositions,
      " | Total midnight floating P/L: ",
      totalFloatingProfit
   );

   return true;
}

bool TryRecoverDailyEquityBaseline(
   datetime dayStart,
   datetime now,
   double &dayStartEquity
)
{
   double overnightFloatingProfit = 0.0;

   if(!CalculateOvernightFloatingProfitAtDayStart(
      dayStart,
      now,
      overnightFloatingProfit
   ))
   {
      Print("SAFETY BLOCK: Overnight floating P/L could not be reconstructed and validated.");
      return false;
   }

   if(!HistorySelect(dayStart, now))
   {
      Print("Historical baseline recovery failed: today's history unavailable. Error: ", GetLastError());
      return false;
   }

   double netAccountChange = 0.0;
   int totalDeals = HistoryDealsTotal();

   for(int i = 0; i < totalDeals; i++)
   {
      ulong ticket = HistoryDealGetTicket(i);

      if(ticket == 0)
      {
         Print("Historical baseline recovery failed: incomplete deal history.");
         return false;
      }

      double profit = HistoryDealGetDouble(ticket, DEAL_PROFIT);
      double commission = HistoryDealGetDouble(ticket, DEAL_COMMISSION);
      double swap = HistoryDealGetDouble(ticket, DEAL_SWAP);
      double fee = HistoryDealGetDouble(ticket, DEAL_FEE);

      if(!MathIsValidNumber(profit) ||
         !MathIsValidNumber(commission) ||
         !MathIsValidNumber(swap) ||
         !MathIsValidNumber(fee))
      {
         Print("Historical baseline recovery failed: invalid deal accounting value.");
         return false;
      }

      netAccountChange += profit + commission + swap + fee;

      if(!MathIsValidNumber(netAccountChange))
      {
         Print("Historical baseline recovery failed: invalid accumulated account changes.");
         return false;
      }
   }

   double currentBalance = AccountInfoDouble(ACCOUNT_BALANCE);

   if(!MathIsValidNumber(currentBalance) || currentBalance <= 0.0)
   {
      Print("Historical baseline recovery failed: current account balance is invalid.");
      return false;
   }

   dayStartEquity =
      currentBalance - netAccountChange + overnightFloatingProfit;

   if(!MathIsValidNumber(dayStartEquity) || dayStartEquity <= 0.0)
   {
      Print("Historical baseline recovery failed: reconstructed opening equity is invalid.");
      return false;
   }

   Print(
      "Historical daily equity recovery: balance=",
      currentBalance,
      " | today's net account changes=",
      netAccountChange,
      " | midnight floating P/L=",
      overnightFloatingProfit,
      " | reconstructed opening equity=",
      dayStartEquity
   );

   return true;
}

bool GetDailyEquityBaseline(double &dayStartEquity)
{
   datetime now = TimeCurrent();
   datetime dayStart = GetServerDayStart();

   int secondsSinceMidnight = (int)(now - dayStart);
   string key = GetDailyEquityBaselineKey();

   // Reuse the persisted baseline for this server date.
   if(GlobalVariableCheck(key))
   {
      dayStartEquity = GlobalVariableGet(key);

      if(!MathIsValidNumber(dayStartEquity) || dayStartEquity <= 0)
      {
         Print("SAFETY BLOCK: Stored daily equity baseline is invalid.");
         return false;
      }

      lastObservedServerDayStart = dayStart;
      return true;
   }

   // Normal path: capture equity when the EA observes the new server day.
   bool observedDayTransition =
      dayStart > lastObservedServerDayStart &&
      secondsSinceMidnight >= 0 &&
      secondsSinceMidnight <= 30;

   if(observedDayTransition)
   {
      dayStartEquity = AccountInfoDouble(ACCOUNT_EQUITY);
      Print("Daily equity baseline captured from observed server-day transition.");
   }
   else
   {
      // Recovery path: reconstruct the baseline from account history.
      Print(
         "Attempting historical daily equity recovery. Server date: ",
         TimeToString(dayStart, TIME_DATE)
      );

      if(!TryRecoverDailyEquityBaseline(dayStart, now, dayStartEquity))
      {
         Print("SAFETY BLOCK: A trustworthy daily equity baseline could not be established.");
         return false;
      }
   }

   if(!MathIsValidNumber(dayStartEquity) || dayStartEquity <= 0)
   {
      Print("SAFETY BLOCK: Reconstructed or captured equity baseline is invalid.");
      return false;
   }

   if(GlobalVariableSet(key, dayStartEquity) == 0)
   {
      Print("Failed to persist daily equity baseline: ", GetLastError());
      return false;
   }

   GlobalVariablesFlush();

   lastObservedServerDayStart = dayStart;

   Print(
      "Daily start-of-day equity baseline saved: ",
      dayStartEquity,
      " | Server date: ",
      TimeToString(dayStart, TIME_DATE)
   );

   return true;
}

// Calculate daily P/L from equity and today's unique opened positions.
bool CalculateDailyAccountMetrics(
   double &dayStartEquity,
   double &dailyPnl,
   int &tradesToday
)
{
   datetime now = TimeCurrent();
   datetime dayStart = GetServerDayStart();

   if(!GetDailyEquityBaseline(dayStartEquity))
      return false;

   if(!HistorySelect(dayStart, now))
   {
      Print("Unable to select today's MT5 account history: ", GetLastError());
      return false;
   }

   ulong openedPositionIds[];
   int totalDeals = HistoryDealsTotal();

   for(int i = 0; i < totalDeals; i++)
   {
      ulong dealTicket = HistoryDealGetTicket(i);
      if(dealTicket == 0)
         continue;

      ulong positionId =
         (ulong)HistoryDealGetInteger(dealTicket, DEAL_POSITION_ID);

      if(positionId == 0)
         continue;

      long entryType =
         HistoryDealGetInteger(dealTicket, DEAL_ENTRY);

      if(entryType == DEAL_ENTRY_IN || entryType == DEAL_ENTRY_INOUT)
      {
         if(!PositionIdExists(openedPositionIds, positionId))
         {
            int newSize = ArraySize(openedPositionIds) + 1;
            ArrayResize(openedPositionIds, newSize);
            openedPositionIds[newSize - 1] = positionId;
         }
      }
   }

   tradesToday = ArraySize(openedPositionIds);

   double currentEquity = AccountInfoDouble(ACCOUNT_EQUITY);
   if(!MathIsValidNumber(currentEquity))
   {
      Print("Current account equity is invalid.");
      return false;
   }

   dailyPnl = currentEquity - dayStartEquity;

   return true;
}

void SendAccountSnapshot()
{
   MqlTick tick;

   if(!SymbolInfoTick(_Symbol, tick))
   {
      Print("Failed to retrieve account snapshot tick: ", GetLastError());
      return;
   }

   int accountMode = (int)AccountInfoInteger(ACCOUNT_TRADE_MODE);
   bool tradeAllowed = (bool)AccountInfoInteger(ACCOUNT_TRADE_ALLOWED);

   string tradeAllowedJson = tradeAllowed ? "true" : "false";

   // Collect open positions
   string positionsJson = "[";
   int totalPositions = PositionsTotal();

   for(int i = 0; i < totalPositions; i++)
   {
      ulong ticket = PositionGetTicket(i);

      if(ticket == 0)
         continue;

      if(i > 0)
         positionsJson += ",";

      string positionSymbol = PositionGetString(POSITION_SYMBOL);
      int positionType = (int)PositionGetInteger(POSITION_TYPE);
      double volume = PositionGetDouble(POSITION_VOLUME);
      double openPrice = PositionGetDouble(POSITION_PRICE_OPEN);
      double stopLoss = PositionGetDouble(POSITION_SL);
      double takeProfit = PositionGetDouble(POSITION_TP);
      double profit = PositionGetDouble(POSITION_PROFIT);

      positionsJson += StringFormat(
         "{\"ticket\":%I64u,\"symbol\":\"%s\",\"type\":%d,"
         "\"volume\":%.8f,\"open_price\":%.8f,"
         "\"stop_loss\":%.8f,\"take_profit\":%.8f,\"profit\":%.2f}",
         ticket,
         positionSymbol,
         positionType,
         volume,
         openPrice,
         stopLoss,
         takeProfit,
         profit
      );
   }

   positionsJson += "]";

   double dayStartEquity = 0.0;
   double dailyPnl = 0.0;
   int tradesToday = 0;

   if(!CalculateDailyAccountMetrics(
      dayStartEquity,
      dailyPnl,
      tradesToday
   ))
   {
      Print("Account snapshot skipped because daily history metrics are unavailable.");
      return;
   }

   string payload = StringFormat(
      "{\"symbol\":\"%s\","
      "\"account_mode\":%d,"
      "\"server\":\"%s\","
      "\"company\":\"%s\","
      "\"balance\":%.2f,"
      "\"equity\":%.2f,"
      "\"free_margin\":%.2f,"
      "\"currency\":\"%s\","
      "\"trade_allowed\":%s,"
      "\"bid\":%.8f,"
      "\"ask\":%.8f,"
      "\"tick_size\":%.8f,"
      "\"tick_value\":%.8f,"
      "\"min_volume\":%.8f,"
      "\"max_volume\":%.8f,"
      "\"volume_step\":%.8f,"
      "\"open_positions\":%s,"
      "\"day_start_equity\":%.2f,"
      "\"daily_pnl\":%.2f,"
      "\"trades_today\":%d,"
      "\"history_timestamp\":\"%s\","
      "\"timestamp\":\"%s\"}",
      _Symbol,
      accountMode,
      AccountInfoString(ACCOUNT_SERVER),
      AccountInfoString(ACCOUNT_COMPANY),
      AccountInfoDouble(ACCOUNT_BALANCE),
      AccountInfoDouble(ACCOUNT_EQUITY),
      AccountInfoDouble(ACCOUNT_MARGIN_FREE),
      AccountInfoString(ACCOUNT_CURRENCY),
      tradeAllowedJson,
      tick.bid,
      tick.ask,
      SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE),
      SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE),
      SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN),
      SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX),
      SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP),
      positionsJson,
      dayStartEquity,
      dailyPnl,
      tradesToday,
      FormatTimestamp(TimeCurrent()),
      FormatTimestamp(TimeCurrent())
   );

   char data[];
   char result[];

   string headers = "Content-Type: application/json\r\n";
   string responseHeaders;

   StringToCharArray(payload, data, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(data, ArraySize(data) - 1);

   ResetLastError();

   int status = WebRequest(
      "POST",
      BackendURL + "/account/snapshot",
      headers,
      5000,
      data,
      result,
      responseHeaders
   );

   if(status == -1)
   {
      Print("Account snapshot transmission failed: ", GetLastError());
      return;
   }

   if(status != 200)
   {
      Print("Account snapshot rejected. HTTP: ", status);
      Print(CharArrayToString(result));
      return;
   }

   Print(
      "Account snapshot sent successfully. Balance: ",
      AccountInfoDouble(ACCOUNT_BALANCE),
      " | Equity: ",
      AccountInfoDouble(ACCOUNT_EQUITY),
      " | Positions: ",
      totalPositions
   );
}

// Send candles for a specific timeframe
void SendCandles(
   ENUM_TIMEFRAMES timeframe,
   string timeframeName
)
{
   MqlRates rates[];

   ArraySetAsSeries(rates, false);

   int copied = CopyRates(
      _Symbol,
      timeframe,
      0,
      CandleCount,
      rates
   );

   if(copied <= 0)
   {
      Print(
         "Failed to retrieve ",
         timeframeName,
         " candles: ",
         GetLastError()
      );
      return;
   }

   string candlesJSON = "";

   for(int i = 0; i < copied; i++)
   {
      if(i > 0)
         candlesJSON += ",";

      candlesJSON += StringFormat(
         "{\"timestamp\":\"%s\",\"open\":%.8f,\"high\":%.8f,\"low\":%.8f,\"close\":%.8f,\"tick_volume\":%I64d,\"real_volume\":%I64d,\"spread\":%d}",
         FormatTimestamp(rates[i].time),
         rates[i].open,
         rates[i].high,
         rates[i].low,
         rates[i].close,
         rates[i].tick_volume,
         rates[i].real_volume,
         rates[i].spread
      );
   }

   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"candles\":[%s]}",
      _Symbol,
      timeframeName,
      candlesJSON
   );

   char data[];
   char result[];

   string headers = "Content-Type: application/json\r\n";
   string responseHeaders;

   StringToCharArray(payload, data, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(data, ArraySize(data) - 1);

   ResetLastError();

   int status = WebRequest(
      "POST",
      BackendURL + "/market/candles",
      headers,
      10000,
      data,
      result,
      responseHeaders
   );

   if(status == -1)
   {
      Print(
         timeframeName,
         " candle transmission failed: ",
         GetLastError()
      );
      return;
   }

   if(status != 200)
   {
      Print(
         timeframeName,
         " candles rejected. HTTP: ",
         status
      );
      Print(CharArrayToString(result));
      return;
   }

   Print(
      timeframeName,
      " candles sent successfully. Count: ",
      copied,
      " | Symbol: ",
      _Symbol
   );
}


string BridgeId;

string ExtractJsonString(const string json, const string key)
{
   string quote = ShortToString(34);
   string marker = quote + key + quote;

   int keyPosition = StringFind(json, marker);
   if(keyPosition < 0)
      return "";

   int colonPosition = StringFind(json, ":", keyPosition);
   if(colonPosition < 0)
      return "";

   int valueStart = StringFind(json, quote, colonPosition + 1);
   if(valueStart < 0)
      return "";

   int valueEnd = StringFind(json, quote, valueStart + 1);
   if(valueEnd < 0)
      return "";

   return StringSubstr(json, valueStart + 1, valueEnd - valueStart - 1);
}

string ExtractJsonNumber(const string json, const string key)
{
   string quote = ShortToString(34);
   string marker = quote + key + quote;

   int keyPosition = StringFind(json, marker);
   if(keyPosition < 0)
      return "";

   int colonPosition = StringFind(json, ":", keyPosition);
   if(colonPosition < 0)
      return "";

   int start = colonPosition + 1;

   while(start < StringLen(json))
   {
      ushort character = StringGetCharacter(json, start);
      if(character != 32 && character != 9)
         break;
      start++;
   }

   int end = start;

   while(end < StringLen(json))
   {
      ushort character = StringGetCharacter(json, end);

      if(character == 44 || character == 125 ||
         character == 32 || character == 10 || character == 13)
         break;

      end++;
   }

   if(end <= start)
      return "";

   return StringSubstr(json, start, end - start);
}


void ReportRejectedStatus(
   const string instructionId,
   const string claimToken,
   const string message
)
{
   string url = BackendURL + "/execution/" + instructionId + "/status";

   string payload = StringFormat(
      "{\"status\":\"REJECTED\",\"execution_result\":{\"mode\":\"VALIDATION_REJECTED\",\"order_placed\":false,\"message\":\"%s\"},\"bridge_id\":\"%s\",\"claim_token\":\"%s\"}",
      message,
      BridgeId,
      claimToken
   );

   char request_data[];
   char response[];
   string response_headers;
   StringToCharArray(payload, request_data, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(request_data, ArraySize(request_data) - 1);

   string headers = "Content-Type: application/json\r\n";
   ResetLastError();

   int status = WebRequest(
      "POST", url, headers, 5000,
      request_data, response, response_headers
   );

   if(status == -1)
   {
      Print("Rejected status reporting failed. Error: ", GetLastError());
      return;
   }

   string response_text = CharArrayToString(response);

   if(status != 200 || StringFind(response_text, "\"success\":true") < 0)
   {
      Print("Rejected status update failed. HTTP: ", status);
      Print(response_text);
      return;
   }

   Print("Invalid instruction successfully marked REJECTED: ", instructionId);
}

void ReportDryRunStatus(const string instructionId, const string claimToken)
{
   string url = BackendURL + "/execution/" + instructionId + "/status";

   string payload = StringFormat(
      "{\"status\":\"DRY_RUN\",\"execution_result\":{\"mode\":\"DRY_RUN\",\"order_placed\":false,\"message\":\"Instruction validated; no order was sent.\"},\"bridge_id\":\"%s\",\"claim_token\":\"%s\"}",
      BridgeId,
      claimToken
   );

   char request_data[];
   char response[];
   string response_headers;

   StringToCharArray(payload, request_data, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(request_data, ArraySize(request_data) - 1);

   string headers = "Content-Type: application/json\r\n";

   ResetLastError();

   int status = WebRequest(
      "POST",
      url,
      headers,
      5000,
      request_data,
      response,
      response_headers
   );

   if(status == -1)
   {
      Print("Dry-run status reporting failed. Error: ", GetLastError());
      return;
   }

   string response_text = CharArrayToString(response);

   if(status != 200 || StringFind(response_text, "\"success\":true") < 0)
   {
      Print("Dry-run status rejected. HTTP: ", status);
      Print(response_text);
      return;
   }

   Print("DRY_RUN successfully recorded by backend.");
   Print("No MT5 order was placed. Instruction ID: ", instructionId);
}


bool ReportExecutionStatus(
   const string instructionId,
   const string claimToken,
   const string executionStatus,
   const string executionResult
)
{
   string url = BackendURL + "/execution/" + instructionId + "/status";

   string payload = StringFormat(
      "{\"status\":\"%s\",\"execution_result\":%s,"
      "\"bridge_id\":\"%s\",\"claim_token\":\"%s\"}",
      executionStatus,
      executionResult,
      BridgeId,
      claimToken
   );

   char requestData[];
   char response[];
   string responseHeaders;

   StringToCharArray(payload, requestData, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(requestData, ArraySize(requestData) - 1);

   string headers = "Content-Type: application/json\r\n";

   ResetLastError();

   int httpStatus = WebRequest(
      "POST",
      url,
      headers,
      5000,
      requestData,
      response,
      responseHeaders
   );

   string responseText = CharArrayToString(response);

   if(httpStatus != 200 ||
      StringFind(responseText, "\"success\":true") < 0)
   {
      Print("Execution status reporting failed. HTTP: ", httpStatus);
      Print(responseText);
      return false;
   }

   Print("Execution status recorded: ", executionStatus);
   return true;
}


void ExecuteDemoInstruction(
   const string instructionId,
   const string claimToken,
   const string direction,
   const double volume,
   const double stopLoss,
   const double takeProfit
)
{
   if(!EnableTradeExecution)
   {
      ReportDryRunStatus(instructionId, claimToken);
      return;
   }

   if(AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
   {
      ReportRejectedStatus(instructionId, claimToken, "Demo account required.");
      return;
   }

   if(!AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) ||
      !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) ||
      !MQLInfoInteger(MQL_TRADE_ALLOWED))
   {
      ReportRejectedStatus(instructionId, claimToken, "MT5 trading permissions are disabled.");
      return;
   }

   long tradeMode = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_MODE);

   if(tradeMode == SYMBOL_TRADE_MODE_DISABLED ||
      tradeMode == SYMBOL_TRADE_MODE_CLOSEONLY ||
      (direction == "BUY" && tradeMode == SYMBOL_TRADE_MODE_SHORTONLY) ||
      (direction == "SELL" && tradeMode == SYMBOL_TRADE_MODE_LONGONLY))
   {
      ReportRejectedStatus(instructionId, claimToken, "Symbol does not permit this trade direction.");
      return;
   }

   double minimumVolume = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maximumVolume = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double volumeStep = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);

   if(volumeStep <= 0 || volume < minimumVolume ||
      volume > maximumVolume ||
      MathAbs(volume / volumeStep - MathRound(volume / volumeStep)) > 0.000001)
   {
      ReportRejectedStatus(instructionId, claimToken, "Volume does not match broker limits.");
      return;
   }

   MqlTick tick;

   if(!SymbolInfoTick(_Symbol, tick) || tick.bid <= 0 || tick.ask <= 0)
   {
      ReportRejectedStatus(instructionId, claimToken, "Valid market prices are unavailable.");
      return;
   }

   double point = SymbolInfoDouble(_Symbol, SYMBOL_POINT);
   double minimumStopDistance =
      (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * point;

   if(direction == "BUY")
   {
      if(stopLoss >= tick.bid || takeProfit <= tick.ask ||
         tick.bid - stopLoss < minimumStopDistance ||
         takeProfit - tick.ask < minimumStopDistance)
      {
         ReportRejectedStatus(instructionId, claimToken, "BUY stop-loss or take-profit is invalid for current prices.");
         return;
      }
   }
   else if(direction == "SELL")
   {
      if(stopLoss <= tick.ask || takeProfit >= tick.bid ||
         stopLoss - tick.ask < minimumStopDistance ||
         tick.bid - takeProfit < minimumStopDistance)
      {
         ReportRejectedStatus(instructionId, claimToken, "SELL stop-loss or take-profit is invalid for current prices.");
         return;
      }
   }
   else
   {
      ReportRejectedStatus(instructionId, claimToken, "Unsupported trade direction.");
      return;
   }

   trade.SetExpertMagicNumber(MagicNumber);
   trade.SetDeviationInPoints(MaxDeviationPoints);

   if(!trade.SetTypeFillingBySymbol(_Symbol))
   {
      ReportRejectedStatus(instructionId, claimToken, "Unable to configure broker order filling.");
      return;
   }

   bool requestAccepted = false;

   if(direction == "BUY")
      requestAccepted = trade.Buy(volume, _Symbol, 0.0, stopLoss, takeProfit, "DTP demo");
   else
      requestAccepted = trade.Sell(volume, _Symbol, 0.0, stopLoss, takeProfit, "DTP demo");

   uint retcode = trade.ResultRetcode();

   if(retcode == TRADE_RETCODE_DONE ||
      retcode == TRADE_RETCODE_DONE_PARTIAL)
   {
      string result = StringFormat(
         "{\"mode\":\"DEMO\",\"order_placed\":true,"
         "\"request_accepted\":%s,\"retcode\":%u,"
         "\"order\":%I64u,\"deal\":%I64u,"
         "\"volume\":%.8f,\"price\":%.8f}",
         requestAccepted ? "true" : "false",
         retcode,
         trade.ResultOrder(),
         trade.ResultDeal(),
         trade.ResultVolume(),
         trade.ResultPrice()
      );

      ReportExecutionStatus(instructionId, claimToken, "EXECUTED", result);
      return;
   }

   string uncertainResult = StringFormat(
      "{\"mode\":\"DEMO\",\"order_placed\":\"UNKNOWN\","
      "\"request_accepted\":%s,\"retcode\":%u,"
      "\"order\":%I64u,\"deal\":%I64u,"
      "\"volume\":%.8f,\"price\":%.8f}",
      requestAccepted ? "true" : "false",
      retcode,
      trade.ResultOrder(),
      trade.ResultDeal(),
      trade.ResultVolume(),
      trade.ResultPrice()
   );

   Print("Broker execution outcome requires reconciliation. Retcode: ", retcode);
   Print(trade.ResultRetcodeDescription());

   ReportExecutionStatus(instructionId, claimToken, "UNCERTAIN", uncertainResult);
}

void PollPendingInstructions()
{
   if(AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
   {
      Print("Claim blocked: Demo account required.");
      return;
   }

   string symbol = _Symbol;
   StringReplace(symbol, " ", "%20");

   string url = BackendURL + "/execution/claim/" + symbol;

   string payload = StringFormat(
      "{\"bridge_id\":\"%s\"}",
      BridgeId
   );

   char request_data[];
   char response[];
   string response_headers;

   StringToCharArray(payload, request_data, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(request_data, ArraySize(request_data) - 1);

   string headers = "Content-Type: application/json\r\n";

   ResetLastError();

   int status = WebRequest(
      "POST",
      url,
      headers,
      5000,
      request_data,
      response,
      response_headers
   );

   if(status == -1)
   {
      Print("Instruction claim failed. Error: ", GetLastError());
      return;
   }

   string response_text = CharArrayToString(response);

   if(status != 200)
   {
      Print("Instruction claim rejected. HTTP: ", status);
      Print(response_text);
      return;
   }

   if(StringFind(response_text, "\"claimed\":true") < 0)
      return;

   string instructionId = ExtractJsonString(response_text, "instruction_id");
   string direction = ExtractJsonString(response_text, "direction");
   string claimToken = ExtractJsonString(response_text, "claim_token");

   string volume = ExtractJsonNumber(response_text, "volume");
   string entryPrice = ExtractJsonNumber(response_text, "entry_price");
   string stopLoss = ExtractJsonNumber(response_text, "stop_loss");
   string takeProfit = ExtractJsonNumber(response_text, "take_profit");

   if(instructionId == "" || direction == "" || claimToken == "" ||
      volume == "" || entryPrice == "" || stopLoss == "" || takeProfit == "")
   {
      Print("Claim response is incomplete. Instruction remains claimed.");
      return;
   }

   Print("Trade instruction successfully claimed.");
   Print("Instruction ID: ", instructionId);
   Print("Direction: ", direction);
   Print("Volume: ", volume);
   Print("Entry: ", entryPrice);
   Print("Stop Loss: ", stopLoss);
   Print("Take Profit: ", takeProfit);
   double parsedVolume = StringToDouble(volume);
   double parsedEntry = StringToDouble(entryPrice);
   double parsedStop = StringToDouble(stopLoss);
   double parsedTarget = StringToDouble(takeProfit);

   if((direction != "BUY" && direction != "SELL") ||
      parsedVolume <= 0 || parsedEntry <= 0 ||
      parsedStop <= 0 || parsedTarget <= 0 ||
      (direction == "BUY" && !(parsedStop < parsedEntry && parsedEntry < parsedTarget)) ||
      (direction == "SELL" && !(parsedTarget < parsedEntry && parsedEntry < parsedStop)))
   {
      Print("Claimed instruction failed validation. No order was placed.");
      ReportRejectedStatus(
         instructionId,
         claimToken,
         "Instruction failed direction, volume, or price validation."
      );
      return;
   }

   Print("Claim token received. Instruction passed validation.");

   ExecuteDemoInstruction(
      instructionId,
      claimToken,
      direction,
      parsedVolume,
      parsedStop,
      parsedTarget
   );
}


// ==============================
// HISTORICAL DEAL SYNCHRONIZATION
// ==============================

string EscapeJsonString(const string inputStr)
{
   string out = inputStr;
   StringReplace(out, "\\", "\\\\");
   StringReplace(out, "\"", "\\\"");
   StringReplace(out, "\r", " ");
   StringReplace(out, "\n", " ");
   StringReplace(out, "\t", " ");
   return out;
}

string MapDealTypeString(const long dealType)
{
   if(dealType == DEAL_TYPE_BUY)
      return "BUY";
   if(dealType == DEAL_TYPE_SELL)
      return "SELL";
   return "OTHER";
}

string MapDealEntryString(const long entryType)
{
   if(entryType == DEAL_ENTRY_IN)
      return "IN";
   if(entryType == DEAL_ENTRY_OUT)
      return "OUT";
   if(entryType == DEAL_ENTRY_INOUT)
      return "INOUT";
   if(entryType == DEAL_ENTRY_OUT_BY)
      return "OUT_BY";
   return "UNKNOWN";
}

string HashServerName64(const string server)
{
   ulong hash = 14695981039346656037; // FNV-1a 64-bit offset basis
   int len = StringLen(server);
   for(int i = 0; i < len; i++)
   {
      hash ^= (ulong)StringGetCharacter(server, i);
      hash *= 1099511628211; // FNV-1a 64-bit prime
   }
   return StringFormat("%016I64X", hash);
}

string HistoryWatermarkVarName()
{
   long login = AccountInfoInteger(ACCOUNT_LOGIN);
   string server = AccountInfoString(ACCOUNT_SERVER);
   return "DTP_HM_" + IntegerToString(login) + "_" + HashServerName64(server);
}

long LoadLocalHistoryWatermarkMsc()
{
   string varName = HistoryWatermarkVarName();
   if(!GlobalVariableCheck(varName))
      return 0;
   double val = GlobalVariableGet(varName);
   if(val <= 0)
      return 0;
   return (long)val;
}

void SaveLocalHistoryWatermarkMsc(const long watermarkMsc)
{
   string varName = HistoryWatermarkVarName();
   if(watermarkMsc <= 0)
   {
      GlobalVariableSet(varName, 0.0);
      return;
   }
   GlobalVariableSet(varName, (double)watermarkMsc);
}

bool FetchBackendHistoryWatermarkMsc(long &outWatermarkMsc)
{
   outWatermarkMsc = 0;
   long login = AccountInfoInteger(ACCOUNT_LOGIN);
   string server = AccountInfoString(ACCOUNT_SERVER);
   if(login <= 0 || StringLen(server) == 0)
   {
      Print("Cannot fetch backend watermark: missing account login or server.");
      return false;
   }

   string encodedServer = server;
   StringReplace(encodedServer, " ", "%20");
   string url = StringFormat(
      "%s/history/deals/watermark?account_login=%I64d&account_server=%s",
      BackendURL,
      login,
      encodedServer
   );

   char data[];
   char result[];
   string responseHeaders;
   ResetLastError();

   int status = WebRequest(
      "GET",
      url,
      "",
      5000,
      data,
      result,
      responseHeaders
   );

   if(status == -1)
   {
      Print("Failed to fetch backend history watermark. WebRequest error: ", GetLastError());
      return false;
   }

   if(status != 200)
   {
      Print("Failed to fetch backend history watermark. HTTP: ", status);
      return false;
   }

   string responseText = CharArrayToString(result);
   string mscStr = ExtractJsonNumber(responseText, "last_deal_time_msc");
   if(StringLen(mscStr) == 0)
   {
      Print("Failed to parse last_deal_time_msc from backend watermark response.");
      return false;
   }

   long parsed = StringToInteger(mscStr);
   if(parsed < 0)
   {
      Print("Invalid negative last_deal_time_msc from backend watermark response: ", parsed);
      return false;
   }

   outWatermarkMsc = parsed;
   return true;
}

bool PostDealSyncBatch(
   const long accountLogin,
   const string accountServer,
   const string dealsJson
)
{
   string payload = StringFormat(
      "{\"account_login\":%I64d,\"account_server\":\"%s\",\"deals\":[%s]}",
      accountLogin,
      EscapeJsonString(accountServer),
      dealsJson
   );

   char data[];
   char result[];
   string headers = "Content-Type: application/json\r\n";
   string responseHeaders;

   StringToCharArray(payload, data, 0, WHOLE_ARRAY, CP_UTF8);
   ArrayResize(data, ArraySize(data) - 1);

   ResetLastError();

   int status = WebRequest(
      "POST",
      BackendURL + "/history/deals/sync",
      headers,
      5000,
      data,
      result,
      responseHeaders
   );

   if(status == -1)
   {
      Print("Deal history sync failed: ", GetLastError());
      return false;
   }

   if(status != 200)
   {
      Print("Deal history sync rejected. HTTP: ", status, " ", CharArrayToString(result));
      return false;
   }

   return true;
}

void SyncHistoricalDeals(const bool initializeFromBackend = false)
{
   long accountLogin = AccountInfoInteger(ACCOUNT_LOGIN);
   string accountServer = AccountInfoString(ACCOUNT_SERVER);
   if(accountLogin <= 0 || StringLen(accountServer) == 0)
      return;

   long localWatermarkMsc = LoadLocalHistoryWatermarkMsc();
   if(initializeFromBackend)
   {
      long backendWatermarkMsc = 0;
      if(FetchBackendHistoryWatermarkMsc(backendWatermarkMsc))
      {
         localWatermarkMsc = backendWatermarkMsc;
         SaveLocalHistoryWatermarkMsc(localWatermarkMsc);
      }
      else
      {
         Print("WARNING: Backend watermark unavailable during init; skipping deal sync and retaining local watermark: ", localWatermarkMsc);
         return;
      }
   }

   datetime fromTime = 0;
   if(localWatermarkMsc > 0)
   {
      long overlapSec = MathMax(0, HistorySyncOverlapSeconds);
      long startSec = (localWatermarkMsc / 1000) - overlapSec;
      fromTime = (startSec > 0) ? (datetime)startSec : 0;
   }

   datetime toTime = TimeCurrent() + 60;
   if(!HistorySelect(fromTime, toTime))
   {
      Print("HistorySelect failed during deal sync: ", GetLastError());
      return;
   }

   int totalDeals = HistoryDealsTotal();
   if(totalDeals <= 0)
      return;

   const int batchLimit = 50;
   string batchJson = "";
   int batchCount = 0;
   long batchMaxMsc = localWatermarkMsc;
   long fromMscBoundary = (long)fromTime * 1000;

   for(int i = 0; i < totalDeals; i++)
   {
      ulong ticket = HistoryDealGetTicket(i);
      if(ticket == 0)
         continue;

      long dealTimeMsc = HistoryDealGetInteger(ticket, DEAL_TIME_MSC);
      if(dealTimeMsc <= 0)
      {
         long sec = HistoryDealGetInteger(ticket, DEAL_TIME);
         dealTimeMsc = sec * 1000;
      }

      if(fromTime > 0 && dealTimeMsc < fromMscBoundary)
         continue;

      double volume = HistoryDealGetDouble(ticket, DEAL_VOLUME);
      string symbol = HistoryDealGetString(ticket, DEAL_SYMBOL);
      if(volume <= 0 || StringLen(symbol) == 0)
         continue;

      long rawDealType = HistoryDealGetInteger(ticket, DEAL_TYPE);
      long rawEntryType = HistoryDealGetInteger(ticket, DEAL_ENTRY);
      ulong positionId = (ulong)HistoryDealGetInteger(ticket, DEAL_POSITION_ID);
      ulong orderTicket = (ulong)HistoryDealGetInteger(ticket, DEAL_ORDER);
      double price = HistoryDealGetDouble(ticket, DEAL_PRICE);
      datetime dealTime = (datetime)HistoryDealGetInteger(ticket, DEAL_TIME);
      double profit = HistoryDealGetDouble(ticket, DEAL_PROFIT);
      double commission = HistoryDealGetDouble(ticket, DEAL_COMMISSION);
      double swap = HistoryDealGetDouble(ticket, DEAL_SWAP);
      double fee = HistoryDealGetDouble(ticket, DEAL_FEE);
      long magic = HistoryDealGetInteger(ticket, DEAL_MAGIC);
      string comment = HistoryDealGetString(ticket, DEAL_COMMENT);

      string dealJson = StringFormat(
         "{\"deal_ticket\":%I64u,\"position_id\":%I64u,\"order_ticket\":%I64u,"
         "\"symbol\":\"%s\",\"deal_type\":\"%s\",\"entry_type\":\"%s\","
         "\"volume\":%.8f,\"price\":%.8f,\"deal_time\":\"%s\",\"deal_time_msc\":%I64d,"
         "\"profit\":%.6f,\"commission\":%.6f,\"swap\":%.6f,\"fee\":%.6f,"
         "\"magic\":%I64d,\"comment\":\"%s\",\"raw_deal_type\":%I64d,\"raw_entry_type\":%I64d}",
         ticket,
         positionId,
         orderTicket,
         EscapeJsonString(symbol),
         MapDealTypeString(rawDealType),
         MapDealEntryString(rawEntryType),
         volume,
         price,
         FormatTimestamp(dealTime),
         dealTimeMsc,
         profit,
         commission,
         swap,
         fee,
         magic,
         EscapeJsonString(comment),
         rawDealType,
         rawEntryType
      );

      if(batchCount > 0)
         batchJson += ",";
      batchJson += dealJson;
      batchCount++;

      if(dealTimeMsc > batchMaxMsc)
         batchMaxMsc = dealTimeMsc;

      if(batchCount >= batchLimit)
      {
         if(!PostDealSyncBatch(accountLogin, accountServer, batchJson))
            return;
         SaveLocalHistoryWatermarkMsc(batchMaxMsc);
         batchJson = "";
         batchCount = 0;
      }
   }

   if(batchCount > 0)
   {
      if(!PostDealSyncBatch(accountLogin, accountServer, batchJson))
         return;
      SaveLocalHistoryWatermarkMsc(batchMaxMsc);
   }
}



// Initialize bridge
int OnInit()
{
   Print("Deriv Trading Bridge v1.09 initialized.");

   BridgeId = StringFormat(
      "%I64d-%I64u-%s",
      AccountInfoInteger(ACCOUNT_LOGIN),
      MagicNumber,
      _Symbol
   );

   Print("Bridge identity: ", BridgeId);

   // Allow trade execution on demo accounts only
   ENUM_ACCOUNT_TRADE_MODE accountMode =
   (ENUM_ACCOUNT_TRADE_MODE)AccountInfoInteger(ACCOUNT_TRADE_MODE);

   Print("Account mode value: ", (int)accountMode);
   Print("Account server: ", AccountInfoString(ACCOUNT_SERVER));
   Print("Account company: ", AccountInfoString(ACCOUNT_COMPANY));
   long swapMode = SymbolInfoInteger(_Symbol, SYMBOL_SWAP_MODE);
   double swapLong = SymbolInfoDouble(_Symbol, SYMBOL_SWAP_LONG);
   double swapShort = SymbolInfoDouble(_Symbol, SYMBOL_SWAP_SHORT);

   Print(
      "SYMBOL SWAP SPECIFICATION | Symbol: ", _Symbol,
      " | Mode: ", EnumToString((ENUM_SYMBOL_SWAP_MODE)swapMode),
      " | Long: ", swapLong,
      " | Short: ", swapShort
   );


   if(accountMode != ACCOUNT_TRADE_MODE_DEMO)
   {
      Print("SAFETY BLOCK: This EA only supports demo accounts.");
      return INIT_FAILED;
   }

   Print("Demo account verified. Trade execution safety check passed.");

   if(accountMode != ACCOUNT_TRADE_MODE_DEMO)
   {
      Print("SAFETY BLOCK: This EA only supports demo accounts.");
      return INIT_FAILED;
   }

   Print("Demo account verified. Trade execution safety check passed.");

   lastObservedServerDayStart = GetServerDayStart();

   if(!EventSetTimer(5))
   {
      Print("Timer setup failed: ", GetLastError());
      return INIT_FAILED;
   }

   // Initial candle history for all five timeframes
   for(int i = 0; i < 5; i++)
   {
      SendCandles(timeframes[i], timeframeNames[i]);

      lastCandleTimes[i] = iTime(
         _Symbol,
         timeframes[i],
         0
      );
   }

   // Initial historical deal synchronization
   SyncHistoricalDeals(true);
   lastHistorySyncTime = TimeCurrent();

   Print("Multi-timeframe market data collection started.");

   return INIT_SUCCEEDED;
}


// Run every five seconds
// Run every five seconds
void OnTimer()
{
   // Continue collecting live market ticks
   SendMarketTick();

   // Continue sending account information
   SendAccountSnapshot();

   // Check for pending trade instructions
   PollPendingInstructions();

   // Incremental historical deal synchronization on configured interval
   datetime nowTime = TimeCurrent();
   if(nowTime - lastHistorySyncTime >= MathMax(5, HistorySyncIntervalSeconds))
   {
      SyncHistoricalDeals(false);
      lastHistorySyncTime = nowTime;
   }

   // Refresh candle data for all five timeframes
   for(int i = 0; i < 5; i++)
   {
      SendCandles(
         timeframes[i],
         timeframeNames[i]
      );

      lastCandleTimes[i] = iTime(
         _Symbol,
         timeframes[i],
         0
      );
   }
}

// Stop bridge
void OnDeinit(const int reason)
{
   EventKillTimer();

   Print("Deriv Trading Bridge stopped.");
}
