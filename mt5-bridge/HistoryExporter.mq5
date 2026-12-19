#property strict
#property script_show_inputs

input int MaxBarsPerTimeframe = 100000;

bool ExportTimeframe(
   string symbol,
   ENUM_TIMEFRAMES timeframe,
   string timeframeName
)
{
   MqlRates rates[];

   ResetLastError();
   int copied = CopyRates(symbol, timeframe, 1, MaxBarsPerTimeframe, rates);

   if(copied <= 0)
   {
      PrintFormat("EXPORT FAILED | %s | Error: %d",
                  timeframeName, GetLastError());
      return false;
   }

   if(!FolderCreate("Backtesting"))
   {
      // Folder may already exist; FileOpen below will verify access.
   }

   string safeSymbol = symbol;
   StringReplace(safeSymbol, " ", "_");

   string filename = "Backtesting\\" + safeSymbol + "_" +
                     timeframeName + ".csv";

   int handle = FileOpen(filename, FILE_WRITE|FILE_CSV|FILE_ANSI, ',');

   if(handle == INVALID_HANDLE)
   {
      PrintFormat("FILE OPEN FAILED | %s | Error: %d",
                  filename, GetLastError());
      return false;
   }

   FileWrite(handle,
             "timestamp",
             "open",
             "high",
             "low",
             "close",
             "tick_volume",
             "spread",
             "real_volume");

   for(int i = 0; i < copied; i++)
   {
      FileWrite(handle,
                TimeToString(rates[i].time, TIME_DATE|TIME_SECONDS),
                DoubleToString(rates[i].open, _Digits),
                DoubleToString(rates[i].high, _Digits),
                DoubleToString(rates[i].low, _Digits),
                DoubleToString(rates[i].close, _Digits),
                rates[i].tick_volume,
                rates[i].spread,
                rates[i].real_volume);
   }

   FileClose(handle);

   PrintFormat(
      "EXPORT SUCCESS | %s | Candles: %d | Oldest: %s | Latest closed: %s | File: %s",
      timeframeName,
      copied,
      TimeToString(rates[0].time, TIME_DATE|TIME_MINUTES),
      TimeToString(rates[copied-1].time, TIME_DATE|TIME_MINUTES),
      filename
   );

   return true;
}

void OnStart()
{
   string symbol = _Symbol;

   Print("========== HISTORICAL EXPORT STARTED: ", symbol, " ==========");

   bool allSuccessful = true;

   allSuccessful = ExportTimeframe(symbol, PERIOD_M1, "M1") && allSuccessful;
   allSuccessful = ExportTimeframe(symbol, PERIOD_M5, "M5") && allSuccessful;
   allSuccessful = ExportTimeframe(symbol, PERIOD_M15, "M15") && allSuccessful;
   allSuccessful = ExportTimeframe(symbol, PERIOD_H1, "H1") && allSuccessful;
   allSuccessful = ExportTimeframe(symbol, PERIOD_H4, "H4") && allSuccessful;

   if(allSuccessful)
      Print("========== ALL HISTORICAL EXPORTS COMPLETED ==========");
   else
      Print("========== EXPORT COMPLETED WITH ERRORS; CHECK LOG ==========");
}
