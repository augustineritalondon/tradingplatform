
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const navigation = [
  { label: "Overview", href: "/", icon: "◫" },
  { label: "Trade", href: "/trade", icon: "⇄" },
  { label: "Market", href: "/market", icon: "⌁" },
  { label: "Strategies", href: "/strategies", icon: "◈" },
  { label: "Trade History", href: "/history", icon: "◷" },
  { label: "Backtesting", href: "/backtesting", icon: "▥" },
  { label: "Risk Management", href: "/risk", icon: "⬡" },
  { label: "Settings", href: "/settings", icon: "⟿" },
];

export default function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="fixed inset-y-0 left-0 z-30 hidden w-[250px] flex-col border-r border-white/[0.07] bg-[#0d1422] lg:flex">
      <div className="flex h-[76px] items-center gap-3 border-b border-white/[0.07] px-6">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-500 text-lg font-bold">
          D
        </div>
        <div>
          <p className="text-sm font-semibold tracking-wide">DERIV TRADER</p>
          <p className="text-[10px] tracking-[2px] text-slate-500">
            TRADING TERMINAL
          </p>
        </div>
      </div>

      <div className="px-5 pt-8">
        <p className="mb-4 text-[10px] font-semibold tracking-[2px] text-slate-500">
          WORKSPACE
        </p>

        <nav className="space-y-1">
          {navigation.map((item) => {
            const active = pathname === item.href;

            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-3 rounded-lg px-4 py-3 text-sm transition ${
                  active
                    ? "border border-blue-400/20 bg-blue-500/10 font-medium text-blue-400"
                    : "text-slate-400 hover:bg-white/[0.04] hover:text-white"
                }`}
              >
                <span className="w-5 text-center text-lg">{item.icon}</span>
                {item.label}

                {item.label === "Backtesting" && (
                  <span className="ml-auto rounded bg-blue-500/15 px-2 py-0.5 text-[9px] text-blue-400">
                    NEW
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="mt-auto p-5">
        <div className="rounded-xl border border-white/[0.07] bg-[#141e30] p-4">
          <div className="mb-3 flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-amber-400" />
            <span className="text-xs font-medium text-slate-300">
              Backend connection
            </span>
          </div>
          <p className="text-xs text-slate-500">
            Backend integration is pending.
          </p>
          <div className="mt-3 rounded-md bg-white/[0.04] px-3 py-2 text-[10px] text-slate-400">
            Integration pending
          </div>
        </div>

        <p className="mt-5 text-center text-[10px] text-slate-600">
          DERIV TRADING PLATFORM · v1.0
        </p>
      </div>
    </aside>
  );
}
