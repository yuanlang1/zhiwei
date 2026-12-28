import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, username: string, password: string) {
  await page.getByLabel("用户名", { exact: true }).fill(username);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
}

test("管理员开户、强制改密、下架与恢复、审计和权限隔离", async ({
  page,
  browser,
  baseURL,
}) => {
  await page.goto("/");
  await login(page, "manager", "fixture-manager-password");
  await expect(page).toHaveURL(/\/admin$/, { timeout: 15000 });
  await expect(page.getByText("近七日回答量")).toBeVisible({ timeout: 15000 });
  const nav = page.getByRole("navigation", { name: "管理后台" });
  const dialog = page.getByRole("dialog");
  await nav.getByText("用户管理").click();
  await page.getByRole("button", { name: "新建用户" }).click();
  await dialog.getByLabel("用户名").fill("author");
  await dialog.getByText("确认新建用户").click();
  const temp = await dialog.locator("code").innerText();
  await dialog.getByText("已保存密码").click();

  const member = await browser.newPage({ baseURL });
  try {
    await member.goto("/");
    await login(member, "author", temp);
    await member.getByLabel("新密码", { exact: true }).fill("author-password");
    await member.getByLabel("确认新密码").fill("author-password");
    await member.getByText("保存新密码").click();
    await login(member, "author", "author-password");
    await member.getByRole("link", { name: "知识库管理" }).click();
    await member.getByRole("button", { name: "新建知识库" }).click();
    const edit = member.getByRole("dialog");
    await edit.getByLabel("知识库名称").fill("课程资料");
    await edit.getByRole("radio", { name: /公开/ }).check();
    await edit.getByRole("button", { name: "创建知识库" }).click();
    await expect(member.getByRole("link", { name: "课程资料" })).toBeVisible();

    await nav.getByText("知识库管理").click();
    const row = page.getByRole("row").filter({ hasText: "课程资料" });
    await row.getByText("下架", { exact: true }).click();
    await dialog.getByLabel("下架原因").fill("请复核内容");
    await dialog.getByText("确认下架").click();
    await expect(row.getByText("已下架")).toBeVisible();
    await member.reload();
    await member.getByRole("button", { name: "管理课程资料" }).click();
    await expect(edit.getByText(/请复核内容/)).toBeVisible();
    await expect(edit.getByRole("radio", { name: /公开/ })).toBeDisabled();
    await row.getByText("恢复共享资格").click();
    await dialog.getByText("确认恢复共享资格").click();
    await expect(row.getByText("正常")).toBeVisible();
    await expect(row.getByText("私密")).toBeVisible();
    await member.goto("/admin");
    await expect(member).toHaveURL(baseURL + "/");
    await expect(member.getByRole("link", { name: "管理后台" })).toHaveCount(0);
  } finally {
    await member.close();
  }
  await nav.getByText("文档与任务").click();
  await page.getByRole("button", { name: "处理任务" }).click();
  await expect(page.getByText("任务 / 文件")).toBeVisible();
  await page.setViewportSize({ width: 375, height: 812 });
  await nav.getByText("系统日志").click();
  await expect(page.getByText("下架知识库")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375);
  await page.getByRole("link", { name: "返回用户端" }).click();
  await page.getByRole("link", { name: "管理后台" }).click();
  await expect(page).toHaveURL(/\/admin$/);
});
