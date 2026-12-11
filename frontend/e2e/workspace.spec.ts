import { expect, type Page, test } from "@playwright/test";

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Workspace token").fill("fixture-browser-workspace");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "New chat" })).toBeVisible();
}

test("session survives reload and logout revokes API access", async ({ page }) => {
  expect((await page.request.get("/contextforge.svg")).status()).toBe(200);
  expect((await page.request.get("/api/v1/memories")).status()).toBe(401);
  await signIn(page);
  await page.reload();
  await expect(page.getByRole("button", { name: "New chat" })).toBeVisible();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to your workspace" })).toBeVisible();
  expect((await page.request.get("/api/v1/memories")).status()).toBe(401);
});

test("manual memory can be saved, recalled, revised and deleted", async ({ page }) => {
  await signIn(page);
  const original = "The observatory notebook has a green cover.";
  const revised = "The observatory notebook has a copper cover.";
  const explorer = page.getByRole("button", { name: "Memory Explorer" });
  await explorer.click();
  await page.getByRole("button", { name: "New memory" }).click();
  await page.getByLabel("Memory content").fill(original);
  await page.getByRole("button", { name: "Save memory" }).click();
  const memory = page.locator("article").filter({ hasText: original });
  await expect(memory).toBeVisible();
  await page.getByText("Developer Tools", { exact: true }).click();
  await page.getByRole("button", { name: "Context Inspector" }).click();
  await page.getByPlaceholder("What context should the engine retrieve?").fill("observatory notebook green cover");
  await page.getByRole("button", { name: "Inspect context" }).click();
  await expect(page.getByRole("region", { name: "Retrieval candidates" }).getByText(original)).toBeVisible();

  await explorer.click();
  await memory.getByRole("button", { name: "Edit & history" }).click();
  await page.getByLabel("Memory content").fill(revised);
  await page.getByRole("button", { name: "Save memory" }).click();
  const updated = page.locator("article").filter({ hasText: revised });
  await updated.getByRole("button", { name: "Edit & history" }).click();
  await expect(page.getByRole("region", { name: "Revision history" }).getByText(original)).toBeVisible();
  await page.getByRole("button", { name: "Cancel edit" }).click();
  await updated.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Delete memory" }).click();
  await expect(page.getByText("No saved memories.")).toBeVisible();
});
