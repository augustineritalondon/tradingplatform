
#property copyright "Deriv Trading Platform"
#property version   "1.06"
#property description "Deriv MT5 Multi-Timeframe Market Data Bridge"

#include <Trade/Trade.mqh>

CTrade trade;

input string BackendURL = "http://127.0.0.1:8000";
input int CandleCount = 100;
input ulong MagicNumber = 20261205;
input int MaxDeviationPoints = 20;
input bool EnableTradeExecution = false;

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
      1,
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


void PollPendingInstructions()
{
   if(AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
   {
      Print("Polling blocked: Demo account required.");
      return;
   }

   string symbol = _Symbol;
   StringReplace(symbol, " ", "%20");

   string url = BackendURL + "/execution/pending/" + symbol;

   char request_data[];
   char response[];
   string response_headers;

   int status = WebRequest(
      "GET",
      url,
      "",
      5000,
      request_data,
      response,
      response_headers
   );

   if(status == -1)
   {
      Print("Polling failed. Error: ", GetLastError());
      return;
   }

   string response_text = CharArrayToString(response);

   Print("Pending instructions HTTP status: ", status);
   Print("Pending instructions response: ", response_text);
}


// Initialize bridge
int OnInit()
{
   Print("Deriv Trading Bridge v1.07 initialized.");

   // Allow trade execution on demo accounts only
   ENUM_ACCOUNT_TRADE_MODE accountMode =
   (ENUM_ACCOUNT_TRADE_MODE)AccountInfoInteger(ACCOUNT_TRADE_MODE);

   Print("Account mode value: ", (int)accountMode);
   Print("Account server: ", AccountInfoString(ACCOUNT_SERVER));
   Print("Account company: ", AccountInfoString(ACCOUNT_COMPANY));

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

   Print("Multi-timeframe market data collection started.");

   return INIT_SUCCEEDED;
}


// Run every five seconds
void OnTimer()
{
   // Continue collecting live market ticks
   SendMarketTick();
   SendAccountSnapshot();
   PollPendingInstructions();

   // Check all five timeframes for new candles
   for(int i = 0; i < 5; i++)
   {
      datetime currentBarTime = iTime(
         _Symbol,
         timeframes[i],
         0
      );

      if(currentBarTime > 0 &&
         currentBarTime != lastCandleTimes[i])
      {
         lastCandleTimes[i] = currentBarTime;

         SendCandles(
            timeframes[i],
            timeframeNames[i]
         );
      }
   }
}

// Stop bridge
void OnDeinit(const int reason)
{
   EventKillTimer();

   Print("Deriv Trading Bridge stopped.");
}
