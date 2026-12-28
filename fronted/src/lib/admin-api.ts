import { createContext } from "react";
import { api, ApiError } from "./knowledge-api";

export const AdminId = createContext("");

export async function adminApi<T>(path: string, init?: RequestInit) {
  try {
    return await api<T>("/api/admin/" + path, init);
  } catch (error) {
    if (error instanceof ApiError && [401, 403].includes(error.status)) {
      window.location.replace("/");
    }
    throw error;
  }
}

export function dateTime(value: string | null) {
  return value
    ? new Date(value).toLocaleString("zh-CN", {
        timeZone: "Asia/Shanghai",
        hour12: false,
        dateStyle: "short",
        timeStyle: "short",
      })
    : "—";
}

export function bytes(value: number) {
  if (value < 1024) return value + " B";
  if (value < 1024 ** 2) return (value / 1024).toFixed(1) + " KiB";
  return (value / 1024 ** 2).toFixed(1) + " MiB";
}

export const states: Record<string, string> = {
  pending: "待处理",
  processing: "处理中",
  ready: "可问答",
  failed: "处理失败",
  queued: "排队中",
  running: "执行中",
  completed: "已完成",
  interrupted: "已中断",
  active: "正常",
  disabled: "已禁用",
  suspended: "已下架",
  success: "成功",
  public: "公开",
  private: "私密",
  admin: "管理员",
  user: "普通用户",
};
