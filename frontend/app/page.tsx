import Sidebar from "./components/Sidebar";

const navigation = [
  { icon: "◫", label: "Overview", active: true },
  { icon: "⌁", label: "Market" },
  { icon: "◈", label: "Strategies" },
  { icon: "◷", label: "Trade History" },
  { icon: "▥", label: "Backtesting" },
  { icon: "⬡", label: "Risk Management" },
];

const markets = [
  { name: "Volatility 10 Index", price: "1,245.82", change: "+0.42%", positive: true },
  { name: "Volatility 25 Index", price: "3,122.21", change: "+0.86%", positive: true },
  { name: "Volatility 50 Index", price: "5,831.40", change: "-0.31%", positive: false },
  { name: "Volatility 75 Index", price: "8,420.15", change: "+1.12%", positive: true },
];

export default function Home() {
  return (
    <main className="min-h-screen bg-[#090e19] text-slate-100">
      <Sidebar />

      <section className="lg:ml-[250px]">
        <header className="sticky top-0 z-10 flex h-[76px] items-center justify-between border-b border-white/[0.07] bg-[#090e19]/95 px-5 backdrop-blur-xl md:px-8">
          <div>
            <p className="text-xs text-slate-500">Workspace / Overview</p>
            <h1 className="mt-1 text-lg font-semibold">Dashboard</h1>
          </div>
          <div className="flex items-center gap-3">
            <div className="rounded-lg border border-amber-400/20 bg-amber-400/[0.07] px-3 py-2 text-[10px] font-semibold tracking-wide text-amber-400">
              DEMO PREVIEW
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-full border border-white/10 bg-[#172338] text-sm font-semibold">
              U
            </div>
          </div>
        </header>

        <div className="space-y-7 p-5 md:p-8">
          <div className="flex flex-col justify-between gap-3 md:flex-row md:items-center">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight">Welcome to your trading terminal</h2>
              <p className="mt-1 text-sm text-slate-500">Monitor your markets, strategy and trading activity.</p>
            </div>
            <div className="flex items-center gap-2 rounded-lg border border-white/[0.08] bg-[#111a29] px-3 py-2 text-xs text-slate-400">
              <span className="h-2 w-2 rounded-full bg-amber-400" />
              Awaiting backend integration
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[
              { label: "Account Balance", value: "—", note: "Awaiting MT5 data", icon: "◉" },
              { label: "Equity", value: "—", note: "Awaiting MT5 data", icon: "⌁" },
              { label: "Open Positions", value: "—", note: "Awaiting MT5 data", icon: "▤" },
              { label: "Today's P/L", value: "—", note: "Awaiting MT5 data", icon: "↗" },
            ].map((card) => (
              <div key={card.label} className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
                <div className="flex items-center justify-between">
                  <p className="text-xs text-slate-400">{card.label}</p>
                  <span className="text-lg text-blue-400">{card.icon}</span>
                </div>
                <p className="mt-4 text-2xl font-semibold tracking-tight">{card.value}</p>
                <p className="mt-2 text-[11px] text-slate-500">{card.note}</p>
              </div>
            ))}
          </div>

          <div className="grid gap-5 xl:grid-cols-[1.7fr_1fr]">
            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-semibold">Market Overview</h3>
                  <p className="mt-1 text-xs text-slate-500">Volatility 25 Index · Price chart</p>
                </div>
                <span className="rounded-md border border-white/[0.08] px-3 py-1.5 text-xs text-slate-400">M15</span>
              </div>
              <div className="mt-6 flex h-[210px] items-center justify-center rounded-lg border border-dashed border-white/[0.10] bg-[#0c1422]">
                <div className="text-center">
                  <div className="mb-3 text-3xl text-slate-600">⌁</div>
                  <p className="text-sm text-slate-400">Live market chart</p>
                  <p className="mt-1 text-xs text-slate-600">Will display MT5 candle data after integration</p>
                </div>
              </div>
              <div className="mt-4 flex flex-wrap gap-5 text-xs text-slate-500">
                <span>Symbol: <strong className="text-slate-300">Volatility 25 Index</strong></span>
                <span>Timeframe: <strong className="text-slate-300">M15</strong></span>
              </div>
            </div>

            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <h3 className="font-semibold">Trading Engine</h3>
              <p className="mt-1 text-xs text-slate-500">Automation controls</p>
              <div className="mt-6 rounded-lg border border-white/[0.07] bg-[#0c1422] p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-slate-400">Trading mode</span>
                  <span className="rounded bg-amber-400/10 px-2 py-1 text-[10px] text-amber-400">DEMO</span>
                </div>
                <p className="mt-4 text-lg font-semibold">Not started</p>
                <p className="mt-1 text-xs text-slate-500">Controls will connect to the execution engine.</p>
              </div>
              <div className="mt-4 space-y-3">
                <div className="flex justify-between text-xs">
                  <span className="text-slate-400">Strategy</span>
                  <span className="text-slate-300">Multi-timeframe SMC</span>
                </div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-400">Execution</span>
                  <span className="text-slate-500">Not connected</span>
                </div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-400">Risk protection</span>
                  <span className="text-slate-500">Not connected</span>
                </div>
              </div>
            </div>
          </div>

          <div className="grid gap-5 xl:grid-cols-2">
            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="font-semibold">Synthetic Markets</h3>
                  <p className="mt-1 text-xs text-slate-500">Market watchlist</p>
                </div>
                <span className="text-xs text-slate-500">4 instruments</span>
              </div>
              <div className="mt-5 space-y-4">
                {markets.map((market) => (
                  <div key={market.name} className="flex items-center justify-between border-b border-white/[0.05] pb-3 last:border-0 last:pb-0">
                    <div>
                      <p className="text-sm font-medium">{market.name}</p>
                      <p className="mt-1 text-xs text-slate-500">{market.price}</p>
                    </div>
                    <span className={`text-xs font-medium ${market.positive ? "text-emerald-400" : "text-red-400"}`}>
                      {market.change}
                    </span>
                  </div>
                ))}
              </div>
              <p className="mt-4 text-[10px] text-amber-400/80">Illustrative values only — not live prices.</p>
            </div>

            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <h3 className="font-semibold">Recent Trading Activity</h3>
              <p className="mt-1 text-xs text-slate-500">Your latest executed trades</p>
              <div className="flex h-[190px] flex-col items-center justify-center text-center">
                <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-white/[0.04] text-xl text-slate-500">◷</div>
                <p className="text-sm text-slate-400">No trading activity yet</p>
                <p className="mt-1 text-xs text-slate-600">Executed trades will appear here.</p>
              </div>
            </div>
          </div>

          <footer className="flex flex-col justify-between gap-2 border-t border-white/[0.07] pt-5 text-[11px] text-slate-600 sm:flex-row">
            <span>Deriv Trading Platform</span>
            <span>Dashboard preview · Backend integration pending</span>
          </footer>
        </div>
      </section>
    </main>
  );
}
