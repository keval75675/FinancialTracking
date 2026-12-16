import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import dayjs from "dayjs";
import Dashboard from "./Dashboard";
import { buildBudget, buildHistory, buildReport } from "../test-utils/budgetFixtures";
import { todayIso } from "../utils/budget";

jest.mock("../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

const api = jest.requireMock("../services/api").default;

// the dashboard charts (recharts) need ResizeObserver, which jsdom does not have
beforeAll(() => {
	(global as any).ResizeObserver = class {
		observe() {}
		unobserve() {}
		disconnect() {}
	};
	// jsdom has no layout, so every chart reports a 0 size - only that known warning is hidden
	const warn = console.warn;
	jest.spyOn(console, "warn").mockImplementation((message?: any, ...rest: any[]) => {
		if (String(message).includes("of chart should be greater than 0")) return;
		warn(message, ...rest);
	});
});

const accounts = [
	{ id: 1, name: "HDFC Savings", current_balance: 10000 },
	{ id: 2, name: "Cash", current_balance: 500 },
];

beforeEach(() => {
	jest.clearAllMocks();
	localStorage.setItem("user", JSON.stringify({ first_name: "Test", last_name: "User" }));
	api.get.mockImplementation(async (url: string) => {
		if (url === "/master/accounts/balances") return { data: accounts };
		if (url === "/budgets?status=ACTIVE") return { data: [buildBudget()] };
		if (url === "/budgets/b-1/report") return { data: buildReport() };
		if (url === "/budgets/b-1/history") return { data: buildHistory() };
		// dashboard reports
		return { data: [] };
	});
});

const renderDashboard = async () => {
	render(
		<MemoryRouter>
			<Dashboard />
		</MemoryRouter>,
	);
	// initial reports loaded
	await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining("/dashboard/cash-flow")));
};

const openBudgetVsActual = async () => {
	fireEvent.click(screen.getByRole("button", { name: "Budget vs Actual" }));
	return screen.findByTestId("report-period");
};

/** as_of sent with the report request */
const reportAsOf = () => {
	const call = api.get.mock.calls.filter(([url]: [string]) => url === "/budgets/b-1/report").pop();
	return call?.[1]?.params?.as_of;
};

describe("Dashboard - Budget vs Actual", () => {
	it("opens the budget vs actual of the current period", async () => {
		await renderDashboard();
		expect(screen.queryByTestId("dashboard-budget")).not.toBeInTheDocument();

		expect(await openBudgetVsActual()).toHaveTextContent("Apr 2025");
		expect(screen.getByRole("heading", { name: "Budget vs Actual" })).toBeInTheDocument();
		expect(api.get).toHaveBeenCalledWith("/budgets?status=ACTIVE");
		// default dashboard period is the current FY - its latest date so far is today
		expect(reportAsOf()).toBe(todayIso());
		expect(screen.getAllByTestId("report-line")).toHaveLength(3);
	});

	it("follows the applied dashboard period", async () => {
		await renderDashboard();

		fireEvent.change(screen.getByDisplayValue("Current Financial Year"), { target: { value: "previousMonth" } });
		fireEvent.click(screen.getByRole("button", { name: "Apply" }));
		const previousMonthStart = dayjs().subtract(1, "month").startOf("month").format("YYYY-MM-DD");
		await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining(`from_date=${previousMonthStart}`)));

		await openBudgetVsActual();
		expect(reportAsOf()).toBe(dayjs().subtract(1, "month").endOf("month").format("YYYY-MM-DD"));
	});

	it("ignores filter changes that were not applied", async () => {
		await renderDashboard();

		fireEvent.change(screen.getByDisplayValue("Current Financial Year"), { target: { value: "previousMonth" } });
		fireEvent.change(screen.getByDisplayValue("All Accounts"), { target: { value: "1" } });

		await openBudgetVsActual();
		expect(reportAsOf()).toBe(todayIso());
		expect(screen.getByTestId("dashboard-budget-notes")).not.toHaveTextContent("account filter");
	});

	it("explains that the account filter does not apply to budgets", async () => {
		await renderDashboard();

		fireEvent.change(screen.getByDisplayValue("All Accounts"), { target: { value: "1" } });
		fireEvent.click(screen.getByRole("button", { name: "Apply" }));
		await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining("account_id=1")));

		await openBudgetVsActual();
		expect(screen.getByTestId("dashboard-budget-notes")).toHaveTextContent(
			"Budgets cover all your accounts - the account filter of the dashboard does not apply here.",
		);
	});

	it("closes the popup", async () => {
		await renderDashboard();
		await openBudgetVsActual();

		fireEvent.keyDown(document.activeElement || document.body, { key: "Escape" }); // a real key press starts at the focused element
		await waitFor(() => expect(screen.queryByTestId("dashboard-budget")).not.toBeInTheDocument());
		// the dashboard itself is still there
		expect(screen.getByRole("button", { name: "Budget vs Actual" })).toBeInTheDocument();
	});
});
