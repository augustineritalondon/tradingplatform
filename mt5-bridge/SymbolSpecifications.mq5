#property strict
#property script_show_inputs

bool ReadSymbolDouble(const string symbol, const ENUM_SYMBOL_INFO_DOUBLE propId, const string propName, double &outValue)
{
   ResetLastError();
   if(!SymbolInfoDouble(symbol, propId, outValue))
   {
      PrintFormat("ERROR: Failed to retrieve %s for %s (error %d).", propName, symbol, GetLastError());
      return false;
   }
   return true;
}

bool ReadSymbolInteger(const string symbol, const ENUM_SYMBOL_INFO_INTEGER propId, const string propName, long &outValue)
{
   ResetLastError();
   if(!SymbolInfoInteger(symbol, propId, outValue))
   {
      PrintFormat("ERROR: Failed to retrieve %s for %s (error %d).", propName, symbol, GetLastError());
      return false;
   }
   return true;
}

void OnStart()
{
   string symbol = _Symbol;

   double point = 0.0;
   double tickSize = 0.0;
   double tickValue = 0.0;
   double tickValueProfit = 0.0;
   double tickValueLoss = 0.0;
   double volumeMin = 0.0;
   double volumeMax = 0.0;
   double volumeStep = 0.0;
   long digits = 0;
   long stopsLevel = 0;

   if(!ReadSymbolDouble(symbol, SYMBOL_POINT, "SYMBOL_POINT", point)) return;
   if(!ReadSymbolInteger(symbol, SYMBOL_DIGITS, "SYMBOL_DIGITS", digits)) return;
   if(!ReadSymbolInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL, "SYMBOL_TRADE_STOPS_LEVEL", stopsLevel)) return;
   if(!ReadSymbolDouble(symbol, SYMBOL_TRADE_TICK_SIZE, "SYMBOL_TRADE_TICK_SIZE", tickSize)) return;
   if(!ReadSymbolDouble(symbol, SYMBOL_TRADE_TICK_VALUE, "SYMBOL_TRADE_TICK_VALUE", tickValue)) return;
   if(!ReadSymbolDouble(symbol, SYMBOL_TRADE_TICK_VALUE_PROFIT, "SYMBOL_TRADE_TICK_VALUE_PROFIT", tickValueProfit)) return;
   if(!ReadSymbolDouble(symbol, SYMBOL_TRADE_TICK_VALUE_LOSS, "SYMBOL_TRADE_TICK_VALUE_LOSS", tickValueLoss)) return;
   if(!ReadSymbolDouble(symbol, SYMBOL_VOLUME_MIN, "SYMBOL_VOLUME_MIN", volumeMin)) return;
   if(!ReadSymbolDouble(symbol, SYMBOL_VOLUME_MAX, "SYMBOL_VOLUME_MAX", volumeMax)) return;
   if(!ReadSymbolDouble(symbol, SYMBOL_VOLUME_STEP, "SYMBOL_VOLUME_STEP", volumeStep)) return;

   if(point <= 0.0)
   {
      PrintFormat("ERROR: Invalid SYMBOL_POINT (%.10f) for %s.", point, symbol);
      return;
   }

   MqlTick tick;
   ResetLastError();
   if(!SymbolInfoTick(symbol, tick))
   {
      PrintFormat("ERROR: Could not retrieve symbol tick for %s (error %d).", symbol, GetLastError());
      return;
   }

   double spreadPoints = (tick.ask - tick.bid) / point;

   PrintFormat(
      "SYMBOL SPECIFICATIONS | %s | Point: %.10f | Digits: %I64d | Stops level: %I64d | "
      "Tick size: %.10f | Tick value: %.10f | Tick value profit: %.10f | Tick value loss: %.10f | "
      "Volume min: %.10f | Volume max: %.10f | Volume step: %.10f | "
      "Bid: %.10f | Ask: %.10f | Spread points: %.2f",
      symbol,
      point,
      digits,
      stopsLevel,
      tickSize,
      tickValue,
      tickValueProfit,
      tickValueLoss,
      volumeMin,
      volumeMax,
      volumeStep,
      tick.bid,
      tick.ask,
      spreadPoints
   );
}
