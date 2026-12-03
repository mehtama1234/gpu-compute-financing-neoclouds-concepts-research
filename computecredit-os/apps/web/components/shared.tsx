"use client";
import { useEffect, useState } from "react";
import {
  ResponsiveContainer,
  ComposedChart,
  Area,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from "recharts";
export function Chart({
  rows,
  keys,
  x,
}: {
  rows: Record<string, unknown>[];
  keys: string[];
  x: string;
}) {
  const [mounted, set] = useState(false);
  useEffect(() => set(true), []);
  return (
    <div className="chart">
      {mounted && (
        <ResponsiveContainer width="100%" height="100%" minWidth={1}>
          <ComposedChart
            data={rows}
            margin={{ left: 10, right: 14, top: 12, bottom: 4 }}
          >
            <CartesianGrid stroke="#273140" strokeDasharray="3 5" />
            <XAxis dataKey={x} stroke="#a1acb9" fontSize={11} />
            <YAxis
              stroke="#a1acb9"
              fontSize={11}
              tickFormatter={(v) =>
                Intl.NumberFormat("en", { notation: "compact" }).format(v)
              }
            />
            <Tooltip
              contentStyle={{
                background: "#141e2b",
                border: "1px solid #334355",
              }}
            />
            <Legend />
            {keys.includes("conservative") && (
              <Area
                dataKey={(row) =>
                  row.conservative == null
                    ? null
                    : [row.conservative, row.dangerous]
                }
                name="Residual range"
                fill="#73e4bd"
                fillOpacity={0.11}
                stroke="none"
                legendType="none"
                isAnimationActive={false}
              />
            )}
            {keys.map((k, i) => (
              <Line
                key={k}
                dataKey={k}
                stroke={
                  ["#7be5bc", "#8fb3ff", "#edbb7f", "#e18192", "#c6a7f3"][i]
                }
                strokeWidth={2}
                dot={false}
              />
            ))}
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
export function Metric({ name, value }: { name: string; value: string }) {
  return (
    <div className="metric">
      <span>{name}</span>
      <strong>{value}</strong>
    </div>
  );
}
export function Pill({ value }: { value: string }) {
  return <span className={"pill " + value}>{value}</span>;
}
export function useError() {
  const [error, set] = useState("");
  async function run(fn: () => Promise<unknown>) {
    set("");
    try {
      await fn();
    } catch (e) {
      set(e instanceof Error ? e.message : String(e));
    }
  }
  return { run, error };
}
