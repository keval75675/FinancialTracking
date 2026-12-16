import { defineConfig } from "@playwright/test";

/** Screenshot harness - see e2e/screens.spec.ts. Starts the dev server on port 3100 (API calls are mocked). */
export default defineConfig({
	testDir: "./e2e",
	outputDir: "./e2e/test-results",
	timeout: 60_000,
	fullyParallel: true,
	workers: 4,
	reporter: "list",
	use: {
		baseURL: "http://localhost:3100",
		deviceScaleFactor: 1,
	},
	projects: [
		{ name: "phone", use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
		{ name: "tablet", use: { viewport: { width: 834, height: 1112 } } },
		{ name: "desktop", use: { viewport: { width: 1440, height: 900 } } },
	],
	webServer: {
		command: "npm start",
		url: "http://localhost:3100",
		reuseExistingServer: true,
		timeout: 180_000,
		env: { PORT: "3100", BROWSER: "none" },
	},
});
