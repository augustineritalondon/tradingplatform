#property strict
#property script_show_inputs

void OnStart()
{
   string symbol = _Symbol;
   ENUM_TIMEFRAMES timeframes[] = {PERIOD_M1, PERIOD_M5, PERIOD_M15, PERIOD_H1, PERIOD_H4};
   string names[] = {"M1", "M5", "M15", "H1", "H4"};

   Print("========== HISTORY AVAILABILITY: ", symbol, " ==========");

   for(int i = 0; i < ArraySize(timeframes); i++)
   {
      MqlRates rates[];
      int copied = CopyRates(symbol, timeframes[i], 0, 100000, rates);
      int bars = Bars(symbol, timeframes[i]);

      datetime oldest = 0;
      datetime newestClosed = 0;

      if(copied > 0)
      {
         oldest = rates[copied - 1].time;
         if(copied > 1)
            newestClosed = rates[1].time;
      }

      PrintFormat("%s | Bars available: %d | Copied: %d | Oldest: %s | Latest closed: %s",
                  names[i], bars, copied,
                  oldest > 0 ? TimeToString(oldest, TIME_DATE|TIME_MINUTES) : "N/A",
                  newestClosed > 0 ? TimeToString(newestClosed, TIME_DATE|TIME_MINUTES) : "N/A");
   }

   Print("========== HISTORY CHECK COMPLETE ==========");
}
