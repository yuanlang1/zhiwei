"use client";

import { useContext } from "react";
import { UserPlus } from "lucide-react";
import { AdminTable, Badge } from "@/components/admin/controls";
import { useActions } from "@/components/admin/use-actions";
import { Button } from "@/components/ui/button";
import { AdminId, adminApi, bytes, dateTime, states } from "@/lib/admin-api";
import { json } from "@/lib/knowledge-api";

type User = {
  id: string;
  username: string;
  system_role: string;
  status: string;
  must_change_password: boolean;
  libraries: number;
  documents: number;
  bytes: number;
  created_at: string;
  last_login_at: string | null;
};

export default function Users() {
  const me = useContext(AdminId);
  const { open, version, dialog } = useActions();
  const columns = ["用户名", "角色", "资料", "最近登录", "状态", "操作"];
  return (
    <>
      <AdminTable<User>
        path="users"
        placeholder="搜索用户名"
        version={version}
        filters={{
          role: ["全部角色", "admin", "user"],
          status: ["全部状态", "active", "disabled"],
        }}
        columns={columns}
        extra={
          <Button
            variant="brand"
            onClick={() =>
              open({
                title: "新建用户",
                description:
                  "创建普通账号和私密的默认知识库，系统将生成临时密码。",
                field: "username",
                run: (username) =>
                  adminApi("users", json("POST", { username })),
              })
            }
          >
            <UserPlus />
            新建用户
          </Button>
        }
        render={(user) => {
          const self = user.id === me,
            active = user.status === "active",
            admin = user.system_role === "admin";
          const path = "users/" + user.id;
          return (
            <>
              <td data-label={columns[0]}>
                <span className="long">
                  {user.username}
                  {self ? "（我）" : ""}
                </span>
              </td>
              <td data-label={columns[1]}>{states[user.system_role]}</td>
              <td data-label={columns[2]}>
                {user.libraries} 个库 · {user.documents} 个文档
              </td>
              <td data-label={columns[3]}>{dateTime(user.last_login_at)}</td>
              <td data-label={columns[4]}>
                <Badge value={user.status} />
                {user.must_change_password && (
                  <small className="muted">待改密</small>
                )}
              </td>
              <td data-label={columns[5]}>
                <button
                  onClick={() =>
                    open({
                      title: "用户详情",
                      description: user.username,
                      details: (
                        <dl className="grid grid-cols-[90px_1fr] gap-3 text-sm">
                          <dt>用户编号</dt>
                          <dd className="break-all">{user.id}</dd>
                          <dt>注册时间</dt>
                          <dd>{dateTime(user.created_at)}</dd>
                          <dt>最近登录</dt>
                          <dd>{dateTime(user.last_login_at)}</dd>
                          <dt>拥有资料</dt>
                          <dd>
                            {user.libraries} 个库 · {user.documents} 个文档
                          </dd>
                          <dt>文件大小</dt>
                          <dd>{bytes(user.bytes)}</dd>
                        </dl>
                      ),
                    })
                  }
                >
                  详情
                </button>
                {!self && (
                  <button
                    className={active ? "danger" : ""}
                    onClick={() =>
                      open({
                        title: active ? "禁用账号" : "启用账号",
                        danger: active,
                        description: active
                          ? `将撤销 ${user.username} 的所有登录会话，并将其公开库改为私密。资料和历史将保留。`
                          : `${user.username} 可以重新登录，其知识库仍保持私密。`,
                        run: () =>
                          adminApi(
                            path + "/status",
                            json("PATCH", {
                              status: active ? "disabled" : "active",
                            }),
                          ),
                      })
                    }
                  >
                    {active ? "禁用" : "启用"}
                  </button>
                )}
                {!self && active && (
                  <button
                    onClick={() =>
                      open({
                        title: "重置密码",
                        danger: true,
                        description: `将退出 ${user.username} 的全部登录会话，并生成新的临时密码。`,
                        run: () =>
                          adminApi(path + "/reset-password", {
                            method: "POST",
                          }),
                      })
                    }
                  >
                    重置密码
                  </button>
                )}
                {active && !user.must_change_password && (
                  <button
                    onClick={() =>
                      open({
                        title: admin ? "取消管理员" : "设为管理员",
                        danger: true,
                        description: admin
                          ? `${user.username} 将立即失去后台管理权限。`
                          : `${user.username} 将能够管理系统账号、共享资格和文档任务。`,
                        run: async () => {
                          await adminApi(
                            path + "/role",
                            json("PATCH", {
                              system_role: admin ? "user" : "admin",
                            }),
                          );
                          if (self) window.location.replace("/");
                          return null;
                        },
                      })
                    }
                  >
                    {admin ? "取消管理员" : "设为管理员"}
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
