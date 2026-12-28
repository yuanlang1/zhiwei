"use client";

import { useState } from "react";
import { AdminTable, Badge } from "@/components/admin/controls";
import { useActions } from "@/components/admin/use-actions";
import { Button } from "@/components/ui/button";
import { adminApi, bytes, dateTime } from "@/lib/admin-api";

type Resource = {
  id: string;
  file_name: string | null;
  library: string;
  owner_name: string;
  uploader_name: string;
  status: string;
  vector_count: number;
  size_bytes: number;
  uploaded_at: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  attempt: number;
  error_code: number | null;
  can_retry: boolean;
};

const reasons: Record<number, string> = {
  40006: "文件解析失败",
  40007: "未提取到文本",
  50001: "存储失败",
  50002: "处理异常",
  50301: "向量服务不可用",
  50302: "向量生成失败",
  40903: "文件正忙",
  42901: "请求次数超限",
};

function elapsed(item: Resource) {
  if (!item.started_at || !item.finished_at) return "—";
  return (
    (
      (Date.parse(item.finished_at) - Date.parse(item.started_at)) /
      1000
    ).toFixed(2) + " 秒"
  );
}

export default function Resources() {
  const [jobs, setJobs] = useState(false);
  const { open, version, dialog } = useActions();
  const columns = [
    jobs ? "任务 / 文件" : "文件",
    "知识库",
    "状态",
    jobs ? "处理耗时" : "大小",
    "切片数",
    jobs ? "提交时间" : "上传时间",
    "操作",
  ];
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Button
          variant={jobs ? "outline" : "brand"}
          aria-pressed={!jobs}
          onClick={() => setJobs(false)}
        >
          文档列表
        </Button>
        <Button
          variant={jobs ? "brand" : "outline"}
          aria-pressed={jobs}
          onClick={() => setJobs(true)}
        >
          处理任务
        </Button>
        <span className="text-sm text-neutral-600 sm:ml-3">
          私密文件仅显示编号和处理信息。
        </span>
      </div>
      <AdminTable<Resource>
        key={String(jobs)}
        path={jobs ? "jobs" : "documents"}
        version={version}
        placeholder="搜索公开文件名、库名或编号"
        filters={{
          status: jobs
            ? [
                "全部状态",
                "queued",
                "running",
                "completed",
                "failed",
                "interrupted",
              ]
            : ["全部状态", "ready", "pending", "processing", "failed"],
        }}
        columns={columns}
        render={(item) => (
          <>
            <td data-label={columns[0]}>
              <span className="long">{item.file_name ?? "私密文件"}</span>
              <span className="muted">
                #{item.id.slice(0, 8)}
                {jobs ? ` · 第 ${item.attempt} 次` : ""}
              </span>
            </td>
            <td data-label={columns[1]}>
              <span className="long">{item.library}</span>
              <span className="muted long">{item.owner_name}</span>
            </td>
            <td data-label={columns[2]}>
              <Badge value={item.status} />
              {item.error_code && (
                <span className="muted">
                  {reasons[item.error_code] ?? "处理异常"}
                </span>
              )}
            </td>
            <td data-label={columns[3]}>
              {jobs ? elapsed(item) : bytes(item.size_bytes)}
            </td>
            <td data-label={columns[4]}>{item.vector_count}</td>
            <td data-label={columns[5]}>
              {dateTime(jobs ? item.created_at : item.uploaded_at)}
            </td>
            <td data-label={columns[6]}>
              <button
                onClick={() =>
                  open({
                    title: jobs ? "任务详情" : "文档详情",
                    description: item.file_name ?? "私密文件",
                    details: (
                      <dl className="grid grid-cols-[80px_1fr] gap-3 text-sm break-all">
                        <dt>编号</dt>
                        <dd>{item.id}</dd>
                        <dt>知识库</dt>
                        <dd>{item.library}</dd>
                        <dt>上传者</dt>
                        <dd>{item.uploader_name}</dd>
                        <dt>切片数</dt>
                        <dd>{item.vector_count}</dd>
                        {jobs && (
                          <>
                            <dt>开始时间</dt>
                            <dd>{dateTime(item.started_at)}</dd>
                            <dt>结束时间</dt>
                            <dd>{dateTime(item.finished_at)}</dd>
                          </>
                        )}
                        {item.error_code && (
                          <>
                            <dt>失败原因</dt>
                            <dd>
                              {reasons[item.error_code] ?? "处理异常"}（
                              {item.error_code}）
                            </dd>
                          </>
                        )}
                      </dl>
                    ),
                  })
                }
              >
                详情
              </button>
              {jobs && item.can_retry && (
                <button
                  onClick={() =>
                    open({
                      title: "重试任务",
                      description: `为任务 #${item.id.slice(0, 8)} 重新排队。处理时可能再次调用向量模型。`,
                      run: () =>
                        adminApi("jobs/" + item.id + "/retry", {
                          method: "POST",
                        }),
                    })
                  }
                >
                  重试
                </button>
              )}
            </td>
          </>
        )}
      />
      {dialog}
    </>
  );
}
