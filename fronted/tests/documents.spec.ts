import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, user: "owner" | "viewer") {
  await page.goto("/");
  await page.getByLabel("用户名", { exact: true }).fill(user);
  await page
    .getByLabel("密码", { exact: true })
    .fill(`fixture-${user}-password`);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByRole("button", { name: "退出" })).toBeVisible();
}

test("双账号上传、处理、问答和引用隔离", async ({ browser, page }) => {
  await login(page, "owner");
  const context = await browser.newContext();
  const viewer = await context.newPage();

  await page.getByRole("button", { name: "知识库文件" }).click();
  await page.getByLabel("上传知识库文件").setInputFiles([
    {
      name: "guide.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("知微说明，引用原文方便核验。"),
    },
    {
      name: "broken.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("damaged PDF"),
    },
  ]);
  const guide = page.getByRole("row").filter({ hasText: "guide.txt" });
  const broken = page.getByRole("row").filter({ hasText: "broken.pdf" });
  await expect(guide.getByText("待处理")).toBeVisible();
  await guide.getByRole("button", { name: "处理", exact: true }).click();
  await expect(guide.getByText("可问答")).toBeVisible();
  await expect(broken.getByText("待处理")).toBeVisible();
  await page.getByRole("button", { name: "全部处理" }).click();
  await expect(broken.getByText("处理失败")).toBeVisible();
  await expect(
    broken.getByRole("button", { name: "重试", exact: true }),
  ).toBeVisible();
  const source = await guide.getByRole("link").getAttribute("href");
  await page.keyboard.press("Escape");

  await page.getByLabel("输入问题").fill("知微如何核验？");
  await page.getByRole("button", { name: "发送" }).click();
  await expect(page.getByText(/知微引用支持原文核验/)).toBeVisible();
  await expect(page.getByRole("button", { name: "查看引用" })).toBeVisible();
  await page.getByRole("button", { name: "查看引用" }).click();
  await expect(page.getByText("知微说明，引用原文方便核验。")).toBeVisible();
  await expect(page.getByRole("link", { name: "打开原文" })).toHaveAttribute(
    "href",
    source!,
  );
  await page.keyboard.press("Escape");
  const threadUrl = page.url();
  await page.reload();
  await expect(page.getByRole("button", { name: "查看引用" })).toBeVisible();

  await login(viewer, "viewer");
  expect((await viewer.request.get(source!)).status()).toBe(404);
  await page.getByRole("link", { name: "知识库管理" }).click();
  await page.getByRole("button", { name: "管理我的知识库" }).click();
  await page.getByRole("radio", { name: /公开/ }).check();
  await page.getByRole("button", { name: "保存" }).click();
  await expect(page.getByText("公开", { exact: true })).toBeVisible();
  expect((await viewer.request.get(source!)).status()).toBe(200);
  await viewer.getByRole("link", { name: "知识库管理" }).click();
  await viewer.getByRole("button", { name: /共享知识库/ }).click();
  await expect(viewer.getByText("owner 共享")).toBeVisible();
  await expect(
    viewer.getByRole("button", { name: "管理我的知识库" }),
  ).toHaveCount(0);
  await viewer.getByRole("link", { name: "我的知识库" }).click();
  await expect(viewer.getByText("共享 · 只读")).toBeVisible();
  await viewer.getByRole("button", { name: "知识库文件" }).click();
  await expect(viewer.getByText("guide.txt")).toBeVisible();
  await expect(viewer.getByRole("button", { name: "上传文件" })).toHaveCount(0);
  await viewer.keyboard.press("Escape");
  await viewer.getByLabel("输入问题").fill("共享库如何核验？");
  await viewer.getByRole("button", { name: "发送" }).click();
  await expect(viewer.getByRole("button", { name: "查看引用" })).toBeVisible();
  const sharedUrl = viewer.url();
  await viewer.goto(threadUrl);
  await expect(
    viewer.getByText("会话或消息不存在。", { exact: true }),
  ).toBeVisible();
  await viewer.goto(sharedUrl);
  await expect(viewer.getByRole("button", { name: "查看引用" })).toBeVisible();
  await page.getByRole("button", { name: "管理我的知识库" }).click();
  await page.getByRole("radio", { name: /私密/ }).check();
  await page.getByRole("button", { name: "保存" }).click();
  await expect(page.getByText("私密", { exact: true })).toBeVisible();
  await viewer.bringToFront();
  await expect(viewer.getByText(/已停止共享/)).toBeVisible({ timeout: 15000 });
  await expect(viewer.getByRole("button", { name: "查看引用" })).toHaveCount(0);
  expect((await viewer.request.get(source!)).status()).toBe(404);
  await context.close();
});
