"use client";

import { useEffect, useState } from "react";
import {
  UsersRound,
  Folders,
  Files,
  MessagesSquare,
  RefreshCw,
} from "lucide-react";
import {
  CartesianGrid,
  LineChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Button } from "@/components/ui/button";
import { adminApi, bytes, states } from "@/lib/admin-api";

type Overview = {
  users: number;
  today_users: number;
  disabled: number;
  libraries: number;
  public: number;
  documents: number;
  states: Record<string, number>;
  bytes: number;
  chunks: number;
  queued: number;
  answers: number;
  trend: { date: string; count: number }[];
};

const services = {
  fastapi: "FastAPI",
  sqlite: "SQLite",
  chroma: "Chroma",
  worker: "Worker",
};
const colors = {
  ready: "#2f6868",
  processing: "#729fce",
  pending: "#e3b461",
  failed: "#c96754",
};

function Distribution({ data }: { data: Overview }) {
  let end = 0;
  const segments = Object.entries(colors).map(([state, color]) => {
    const start = end;
    end += (100 * (data.states[state] ?? 0)) / (data.documents || 1);
    return `${color} ${start}% ${end}%`;
  });
  return (
    <section className="panel p-5">
      <h2>文档状态</h2>
      <div className="mt-5 flex min-h-52 flex-wrap items-center justify-evenly gap-6">
        <div
          className="grid size-36 place-items-center rounded-full"
          style={{
            background: data.documents
              ? "conic-gradient(" + segments.join(",") + ")"
              : "#edf1f0",
          }}
        >
          <div className="grid size-28 place-content-center rounded-full bg-white text-center">
            <strong className="text-2xl font-semibold">{data.documents}</strong>
            <span className="text-xs text-neutral-500">全部文档</span>
          </div>
        </div>
        <ul className="space-y-4 text-sm">
          {Object.entries(colors).map(([state, color]) => (
            <li
              key={state}
              className="flex items-center gap-2"
            >
              <span
                className="size-2 rounded-full"
                style={{ background: color }}
              />
              {states[state]}
              <strong className="ml-auto pl-5 font-medium">
                {data.states[state] ?? 0}
              </strong>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function Statistics({ data }: { data: Overview }) {
  const cards = [
    {
      title: "用户总数",
      icon: UsersRound,
      value: data.users,
      detail: `今日新增 ${data.today_users} · 已禁用 ${data.disabled}`,
    },
    {
      title: "知识库",
      icon: Folders,
      value: data.libraries,
      detail: `公开 ${data.public} · 私密 ${data.libraries - data.public}`,
    },
    {
      title: "文档总数",
      icon: Files,
      value: data.documents,
      detail: `${bytes(data.bytes)} · ${data.chunks} 个切片`,
    },
    {
      title: "累计回答",
      icon: MessagesSquare,
      value: data.answers,
      detail: `今日完成 ${data.trend.at(-1)?.count ?? 0} 次`,
    },
  ];
  return (
    <>
      <div className="grid grid-cols-2 gap-3 min-[1120px]:grid-cols-4 md:gap-5">
        {cards.map(({ title, value, detail, icon: Icon }) => (
          <section
            className="panel p-4 sm:p-5"
            key={title}
          >
            <div className="flex items-center justify-between text-sm text-[#4c6062]">
              {title}
              <Icon className="size-5 text-[#407570]" />
            </div>
            <p className="my-2 text-3xl font-semibold tracking-tight">
              {value.toLocaleString()}
            </p>
            <p className="text-xs text-[#627576] sm:text-sm">{detail}</p>
          </section>
        ))}
      </div>
      <div className="grid gap-5 min-[1120px]:grid-cols-[1.5fr_1fr]">
        <section className="panel min-w-0 p-5">
          <div className="flex items-center justify-between">
            <h2>近七日回答量</h2>
            <span className="text-xs text-neutral-500">
              共 {data.trend.reduce((sum, day) => sum + day.count, 0)} 次
            </span>
          </div>
          <div className="mt-5 h-52 text-xs">
            <ResponsiveContainer
              width="100%"
              height="100%"
            >
              <LineChart
                data={data.trend}
                margin={{ top: 8, right: 18, bottom: 0, left: 0 }}
              >
                <CartesianGrid
                  vertical={false}
                  stroke="#e5ecec"
                  strokeDasharray="4 4"
                />
                <XAxis
                  dataKey="date"
                  tickFormatter={(date) => date.slice(5).replace("-", "/")}
                  axisLine={false}
                  tickLine={false}
                  tickMargin={10}
                />
                <YAxis
                  width={30}
                  allowDecimals={false}
                  axisLine={false}
                  tickLine={false}
                  domain={[0, (max: number) => Math.max(1, max)]}
                />
                <Tooltip />
                <Line
                  type="monotone"
                  dataKey="count"
                  name="回答次数"
                  stroke="#2f6868"
                  strokeWidth={2.5}
                  dot={{ r: 3, fill: "#fff" }}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>
        <Distribution data={data} />
      </div>
    </>
  );
}

export default function Dashboard() {
  const [data, setData] = useState<Overview>();
  const [health, setHealth] = useState<Record<string, boolean>>();
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    const request = new AbortController();
    const options = { signal: request.signal };
    void adminApi<Overview>("overview", options)
      .then(setData)
      .catch((err) => {
        if (!request.signal.aborted) setError(err.message);
      });
    void adminApi<Record<string, boolean>>("health", options)
      .then(setHealth)
      .catch(() => {
        if (!request.signal.aborted) setHealth({});
      });
    return () => request.abort();
  }, [refresh]);
  return (
    <div className="space-y-5">
      {error ? (
        <p
          role="alert"
          className="text-red-700"
        >
          {error}
        </p>
      ) : data ? (
        <Statistics data={data} />
      ) : (
        <p>正在读取数据…</p>
      )}
      <section className="panel p-5">
        <div className="flex flex-wrap items-center gap-3">
          <h2>服务状态</h2>
          {data && (
            <span className="text-sm text-neutral-500">
              排队任务 {data.queued}
            </span>
          )}
          <Button
            variant="outline"
            size="sm"
            className="ml-auto"
            onClick={() => {
              setError("");
              setHealth(undefined);
              setRefresh((v) => v + 1);
            }}
          >
            <RefreshCw />
            刷新数据
          </Button>
        </div>
        <ul className="mt-4 grid grid-cols-2 gap-4 border-t pt-5 text-sm sm:grid-cols-4">
          {Object.entries(services).map(([key, name]) => {
            const up = health?.[key];
            return (
              <li
                key={key}
                className="flex flex-wrap items-center gap-2"
              >
                <span
                  className={`size-2 rounded-full ${up === undefined ? "bg-neutral-300" : up ? "bg-emerald-600" : "bg-orange-600"}`}
                />
                {name}
                <span className="text-xs text-neutral-500">
                  {!health
                    ? "检测中"
                    : up === undefined
                      ? "未知"
                      : up
                        ? "正常"
                        : key === "worker"
                          ? "未运行"
                          : "不可用"}
                </span>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
