import { expect, test } from "@playwright/test";

test("多库管理、搜索、切换与删除确认", async ({ page }) => {
  await page.goto("/knowledge-bases");
  await page.getByLabel("用户名", { exact: true }).fill("owner");
  await page.getByLabel("密码", { exact: true }).fill("fixture-owner-password");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  const create = page.getByRole("button", { name: "新建知识库" });
  const dialog = page.getByRole("dialog");
  const name = dialog.getByLabel("知识库名称");
  const save = dialog.getByRole("button", { name: "创建知识库" });
  await create.click();
  await expect(dialog.getByRole("radio", { name: /私密/ })).toBeChecked();
  await name.fill("论文知识库");
  await save.click();
  await expect(page.getByRole("link", { name: "论文知识库" })).toBeVisible();
  await create.click();
  await name.fill(" 论文知识库 ");
  await save.click();
  await expect(dialog.getByRole("alert")).toContainText("同名");
  await name.fill("报告知识库");
  await dialog.getByRole("radio", { name: /公开/ }).check();
  await save.click();
  const reports = page.getByRole("article").filter({ hasText: "报告知识库" });
  await expect(reports.getByText("公开")).toBeVisible();
  const search = page.getByLabel("搜索知识库");
  await search.fill("论文");
  await expect(reports).toHaveCount(0);
  await search.clear();
  await page.getByRole("button", { name: "管理报告知识库" }).click();
  await name.fill("年度报告");
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByRole("link", { name: "年度报告" })).toBeVisible();
  await page.getByRole("link", { name: "论文知识库" }).click();
  await page.getByLabel("输入问题").fill("文件清单");
  await page.getByRole("button", { name: "发送" }).click();
  await expect(page.getByText("当前知识库暂无文件。")).toBeVisible();
  const paperThread = new URL(page.url()).searchParams.get("threadId")!;
  expect(paperThread).toBeTruthy();
  await page.getByLabel("选择知识库").selectOption({ label: "年度报告" });
  await expect(page.getByText("公开", { exact: true })).toBeVisible();
  await expect(page.getByText("当前知识库暂无文件。")).toHaveCount(0);
  await expect(page).not.toHaveURL(/threadId/);
  const reportUrl = page.url();
  await page.goto(`${reportUrl}&threadId=${paperThread}`);
  await expect(page.getByText("会话或消息不存在。")).toBeVisible();
  await expect(page.getByLabel("输入问题")).toBeDisabled();
  await page.goto(reportUrl);
  await expect(
    page.getByLabel("选择知识库").locator("option:checked"),
  ).toHaveText("年度报告");
  await page.getByLabel("选择知识库").selectOption({ label: "论文知识库" });
  await page.getByRole("button", { name: "文件清单" }).click();
  await expect(page.getByText("当前知识库暂无文件。")).toBeVisible();
  await page.getByRole("link", { name: "知识库管理" }).click();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: "管理年度报告" }).click();
  await dialog.getByRole("button", { name: "删除" }).click();
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("link", { name: "年度报告" })).toBeVisible();
  for (const title of ["年度报告", "论文知识库"]) {
    await page.getByRole("button", { name: `管理${title}` }).click();
    await dialog.getByRole("button", { name: "删除" }).click();
    await dialog.getByRole("button", { name: "确认删除" }).click();
    await expect(page.getByRole("link", { name: title })).toHaveCount(0);
  }
  await expect(page.getByRole("link", { name: "我的知识库" })).toBeVisible();
});
