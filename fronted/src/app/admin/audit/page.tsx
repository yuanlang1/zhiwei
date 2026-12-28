"use client";

import { AdminTable, Badge } from "@/components/admin/controls";
import { dateTime } from "@/lib/admin-api";

type Entry = {
  id: string;
  created_at: string;
  admin_name: string;
  action: string;
  target_type: "user" | "knowledge_base" | "job";
  target_id: string;
  result: string;
};
const kinds = { user: "用户", knowledge_base: "知识库", job: "处理任务" };

export default function Audit() {
  const columns = [
    "操作时间",
    "操作人",
    "操作",
    "对象类型",
    "对象编号",
    "结果",
  ];
  return (
    <AdminTable<Entry>
      path="logs"
      placeholder="搜索管理员或对象编号"
      columns={columns}
      render={(row) => (
        <>
          <td data-label={columns[0]}>{dateTime(row.created_at)}</td>
          <td data-label={columns[1]}>
            <span className="long">{row.admin_name}</span>
          </td>
          <td data-label={columns[2]}>{row.action}</td>
          <td data-label={columns[3]}>{kinds[row.target_type]}</td>
          <td data-label={columns[4]}>
            <code className="text-xs select-all">{row.target_id}</code>
          </td>
          <td data-label={columns[5]}>
            {row.result === "failed" ? (
              <span className="text-red-700">失败</span>
            ) : (
              <Badge value={row.result} />
            )}
          </td>
        </>
      )}
    />
  );
}
