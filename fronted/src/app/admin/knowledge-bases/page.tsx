"use client";

import { AdminTable, Badge } from "@/components/admin/controls";
import { useActions } from "@/components/admin/use-actions";
import { adminApi, bytes, dateTime } from "@/lib/admin-api";
import { json } from "@/lib/knowledge-api";

type Library = {
  id: string;
  name: string;
  owner_name: string;
  visibility: string;
  moderation_status: string;
  suspended_reason: string | null;
  created_at: string;
  documents: number;
  ready: number;
  bytes: number;
};

export default function Libraries() {
  const { open, version, dialog } = useActions();
  const columns = [
    "知识库",
    "创建者",
    "可见性",
    "可问答 / 文档",
    "占用空间",
    "状态",
    "操作",
  ];
  return (
    <>
      <AdminTable<Library>
        path="knowledge-bases"
        placeholder="搜索知识库或创建者"
        version={version}
        filters={{
          visibility: ["全部可见性", "private", "public"],
          status: ["全部状态", "active", "suspended"],
        }}
        columns={columns}
        render={(item) => {
          const down = item.moderation_status === "suspended";
          return (
            <>
              <td data-label={columns[0]}>
                <span className="long">{item.name}</span>
              </td>
              <td data-label={columns[1]}>
                <span className="long">{item.owner_name}</span>
              </td>
              <td data-label={columns[2]}>
                <Badge value={item.visibility} />
              </td>
              <td data-label={columns[3]}>
                {item.ready} / {item.documents}
              </td>
              <td data-label={columns[4]}>{bytes(item.bytes)}</td>
              <td data-label={columns[5]}>
                <Badge value={item.moderation_status} />
              </td>
              <td data-label={columns[6]}>
                <button
                  onClick={() =>
                    open({
                      title: "知识库详情",
                      description: item.name,
                      details: (
                        <dl className="grid grid-cols-[90px_1fr] gap-3 text-sm break-all">
                          <dt>创建者</dt>
                          <dd>{item.owner_name}</dd>
                          <dt>创建时间</dt>
                          <dd>{dateTime(item.created_at)}</dd>
                          <dt>知识库编号</dt>
                          <dd>{item.id}</dd>
                          <dt>可问答比例</dt>
                          <dd>
                            {item.documents
                              ? Math.round(
                                  (100 * item.ready) / item.documents,
                                ) + "%"
                              : "暂无文档"}
                          </dd>
                          {down && (
                            <>
                              <dt>下架原因</dt>
                              <dd>{item.suspended_reason}</dd>
                            </>
                          )}
                        </dl>
                      ),
                    })
                  }
                >
                  详情
                </button>
                {(down || item.visibility === "public") && (
                  <button
                    className={down ? "" : "danger"}
                    onClick={() =>
                      open({
                        title: down ? "恢复共享资格" : "下架",
                        field: down ? undefined : "reason",
                        danger: !down,
                        description: down
                          ? `「${item.name}」将保持私密，创建者可以自行重新公开。`
                          : `「${item.name}」将立即停止共享，创建者可以继续使用，但无法重新公开。下架原因将展示给创建者。`,
                        run: (reason) =>
                          adminApi(
                            "knowledge-bases/" + item.id + "/status",
                            json("PATCH", {
                              status: down ? "active" : "suspended",
                              reason,
                            }),
                          ),
                      })
                    }
                  >
                    {down ? "恢复共享资格" : "下架"}
                  </button>
                )}
              </td>
            </>
          );
        }}
      />
      {dialog}
    </>
  );
}
