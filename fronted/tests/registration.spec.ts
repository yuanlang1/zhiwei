import { expect, test } from "@playwright/test";

test("从登录页注册并进入新账号的私有知识库", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "注册新账号" }).click();

  const form = page.locator("form");
  const username = page.getByLabel("用户名", { exact: true });
  const password = page.getByLabel("密码", { exact: true });
  const register = page.getByRole("button", { name: "注册", exact: true });
  await username.fill("viewer");
  await password.fill("new-account-password");
  await register.click();
  await expect(form.getByRole("alert")).toHaveText("用户名已存在。");

  await username.fill("  new-account  ");
  await register.click();
  await expect(form.getByRole("status")).toHaveText("注册成功，请登录。");
  await expect(username).toHaveValue("new-account");
  await expect(password).toHaveValue("");

  await password.fill("new-account-password");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByRole("button", { name: "退出" })).toBeVisible();
  await expect(
    page
      .getByLabel("选择知识库")
      .locator('optgroup[label="我的知识库"] option'),
  ).toHaveText("我的知识库");
});
