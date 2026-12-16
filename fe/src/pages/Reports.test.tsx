import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import FinancialOverviewPage from "./Reports";
import { financialOverviewService } from "../services/financialOverviewService";
import { masterDataService } from "../services/masterDataService";
import {
	buildInvestmentOverview,
	buildLiabilityOverview,
	buildOverview,
	buildReport,
	buildTransactionList,
} from "../test-utils/financialOverviewFixtures";
import { defaultIncomeExpenseFilter } from "../constants/financialOverview";

jest.mock("../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

jest.mock("../services/financialOverviewService", () => ({
	financialOverviewService: {
		getOverview: jest.fn(),
		getIncomeExpenseReport: jest.fn(),
		getInvestments: jest.fn(),
		getLiabilities: jest.fn(),
		getTransactions: jest.fn(),
	},
}));

jest.mock("../services/masterDataService", () => ({
	masterDataService: {
		getTypes: jest.fn(),
		getCategories: jest.fn(),
		getSubCategories: jest.fn(),
		getAccounts: jest.fn(),
	},
}));

// These tests drive whole flows like a user. When every suite runs in
// parallel on a busy machine, one test can need more than jest's default 5s.
jest.setTimeout(15000);

const mockedService = financialOverviewService as jest.Mocked<typeof financialOverviewService>;
const mockedMaster = masterDataService as jest.Mocked<typeof masterDataService>;

const accounts = [
	{ id: 1, name: "HDFC Savings", current_balance: 10000, opening_balance: 0 },
	{ id: 2, name: "Cash", current_balance: 500, opening_balance: 0 },
];

// recharts needs ResizeObserver, which jsdom does not have
beforeAll(() => {
	(global as any).ResizeObserver = class {
		observe() {}
		unobserve() {}
		disconnect() {}
	};
	const warn = console.warn;
	jest.spyOn(console, "warn").mockImplementation((message?: any, ...rest: any[]) => {
		if (String(message).includes("of chart should be greater than 0")) return;
		warn(message, ...rest);
	});
});

beforeEach(() => {
	jest.clearAllMocks();
	localStorage.setItem("user", JSON.stringify({ first_name: "Test", last_name: "User" }));
	mockedService.getOverview.mockResolvedValue(buildOverview());
	mockedService.getIncomeExpenseReport.mockResolvedValue(buildReport());
	mockedService.getTransactions.mockResolvedValue(buildTransactionList());
	mockedService.getInvestments.mockResolvedValue(buildInvestmentOverview());
	mockedService.getLiabilities.mockResolvedValue(buildLiabilityOverview());
	mockedMaster.getAccounts.mockResolvedValue(accounts);
});

function LocationDisplay() {
	const location = useLocation();
	return <div data-testid='location'>{`${location.pathname}${location.search}`}</div>;
}

const renderPage = (url: string = "/overview") =>
	render(
		<MemoryRouter initialEntries={[url]}>
			<Routes>
				<Route
					path='/overview'
					element={
						<>
							<FinancialOverviewPage />
							<LocationDisplay />
						</>
					}
				/>
			</Routes>
		</MemoryRouter>,
	);

const location = () => screen.getByTestId("location").textContent;
const tab = (name: string) => screen.getByRole("tab", { name });
const lastReportFilter = () => mockedService.getIncomeExpenseReport.mock.calls[mockedService.getIncomeExpenseReport.mock.calls.length - 1][0];

const openIncomeExpense = async () => {
	fireEvent.click(tab("Income & Expense"));
	await screen.findByTestId("report-range");
};

describe("Reports - tabs", () => {
	it("opens on the income & expense tab", async () => {
		renderPage();

		expect(screen.getByRole("heading", { name: "Reports", level: 1 })).toBeInTheDocument();
		expect(tab("Income & Expense")).toHaveAttribute("aria-selected", "true");
		expect(await screen.findByTestId("report-range")).toBeInTheDocument();
		expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledWith(defaultIncomeExpenseFilter);
		await waitFor(() => expect(mockedMaster.getAccounts).toHaveBeenCalled());
		expect(screen.getByLabelText("Period")).toHaveValue("FY_TO_DATE");
		expect(screen.getByTestId("report-range")).toHaveTextContent("Financial Year to Date");
		expect(screen.getByTestId("report-comparison")).toHaveTextContent("Previous Period");
		// net worth, attention and upcoming moved to Home
		expect(screen.queryByRole("tab", { name: "Overview" })).not.toBeInTheDocument();
		expect(mockedService.getOverview).not.toHaveBeenCalled();
		// the other tabs are loaded when they are opened
		expect(mockedService.getInvestments).not.toHaveBeenCalled();
	});

	it("opens old links to the overview tab on income & expense", async () => {
		renderPage("/overview?tab=overview");

		expect(await screen.findByTestId("report-range")).toBeInTheDocument();
		expect(tab("Income & Expense")).toHaveAttribute("aria-selected", "true");
	});

	it("keeps the tabs loaded while switching", async () => {
		renderPage();
		await screen.findByTestId("report-range");

		fireEvent.click(tab("Investments"));
		await screen.findByTestId("holdings-table");
		await openIncomeExpense();

		expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(1);
		expect(mockedService.getInvestments).toHaveBeenCalledTimes(1);
		expect(mockedMaster.getAccounts).toHaveBeenCalledTimes(1);
	});

	it("refreshes the tab on screen", async () => {
		renderPage();
		await screen.findByTestId("report-range");

		fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
		await waitFor(() => expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(2));

		fireEvent.click(tab("Investments"));
		await screen.findByTestId("holdings-table");
		fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
		await waitFor(() => expect(mockedService.getInvestments).toHaveBeenCalledTimes(2));
		expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(2);
	});

	it("opens the period of a Home cash flow card", async () => {
		renderPage("/overview?tab=income-expense&period=THIS_MONTH");

		await screen.findByTestId("report-range");
		expect(lastReportFilter()).toEqual({ ...defaultIncomeExpenseFilter, period: "THIS_MONTH" });
		expect(screen.getByLabelText("Period")).toHaveValue("THIS_MONTH");
	});
});

describe("Financial Overview - income & expense filter", () => {
	it("reads the applied filter from the url", async () => {
		renderPage("/overview?tab=income-expense&period=LAST_MONTH&compare=NONE&account_id=2&include_in_reports=true");

		await screen.findByTestId("report-range");
		expect(lastReportFilter()).toEqual({
			...defaultIncomeExpenseFilter,
			period: "LAST_MONTH",
			compare: "NONE",
			account_id: "2",
			include_in_reports: true,
		});
		expect(mockedService.getOverview).not.toHaveBeenCalled();
		expect(screen.getByLabelText("Compare With")).toHaveValue("NONE");
		expect(screen.getByLabelText("Include categories excluded from reports")).toBeChecked();
	});

	it("applies a changed filter with the Apply button only", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");

		fireEvent.change(screen.getByLabelText("Period"), { target: { value: "LAST_QUARTER" } });
		fireEvent.change(screen.getByLabelText("Compare With"), { target: { value: "SAME_PERIOD_LAST_YEAR" } });
		expect(screen.getByTestId("filter-not-applied")).toBeInTheDocument();
		// nothing loaded yet
		expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(1);

		fireEvent.click(screen.getByRole("button", { name: "Apply" }));

		await waitFor(() => expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(2));
		expect(lastReportFilter()).toEqual({ ...defaultIncomeExpenseFilter, period: "LAST_QUARTER", compare: "SAME_PERIOD_LAST_YEAR" });
		expect(location()).toBe("/overview?tab=income-expense&period=LAST_QUARTER&compare=SAME_PERIOD_LAST_YEAR");
		await waitFor(() => expect(screen.queryByTestId("filter-not-applied")).not.toBeInTheDocument());
	});

	it("applies a custom range", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");

		fireEvent.change(screen.getByLabelText("Period"), { target: { value: "CUSTOM" } });
		fireEvent.change(screen.getByLabelText("From Date"), { target: { value: "2025-02-10" } });
		fireEvent.change(screen.getByLabelText("To Date"), { target: { value: "2025-03-05" } });
		fireEvent.click(screen.getByRole("button", { name: "Apply" }));

		await waitFor(() => expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(2));
		expect(lastReportFilter()).toEqual(expect.objectContaining({ period: "CUSTOM", from_date: "2025-02-10", to_date: "2025-03-05" }));
		expect(location()).toContain("period=CUSTOM&from_date=2025-02-10&to_date=2025-03-05");
	});

	it("does not apply an invalid custom range", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");

		fireEvent.change(screen.getByLabelText("Period"), { target: { value: "CUSTOM" } });
		fireEvent.change(screen.getByLabelText("From Date"), { target: { value: "2025-03-10" } });
		// errors are shown once Apply is clicked
		expect(screen.queryByText("To date is required.")).not.toBeInTheDocument();
		fireEvent.click(screen.getByRole("button", { name: "Apply" }));

		expect(screen.getByText("To date is required.")).toBeInTheDocument();
		fireEvent.change(screen.getByLabelText("To Date"), { target: { value: "2025-03-01" } });
		expect(screen.getByText("To date must be on or after the from date.")).toBeInTheDocument();
		expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(1);
	});

	it("reloads the report when applied without changes", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");

		fireEvent.click(screen.getByRole("button", { name: "Apply" }));
		await waitFor(() => expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(2));
		expect(lastReportFilter()).toEqual(defaultIncomeExpenseFilter);
	});

	it("resets the filter - applied with Apply", async () => {
		renderPage("/overview?tab=income-expense&period=LAST_MONTH&granularity=WEEK");
		await screen.findByTestId("report-range");

		fireEvent.click(screen.getByRole("button", { name: "Reset" }));
		expect(screen.getByLabelText("Period")).toHaveValue("FY_TO_DATE");
		expect(screen.getByLabelText("Group By")).toHaveValue("AUTO");
		expect(screen.getByTestId("filter-not-applied")).toBeInTheDocument();
		expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(1);

		fireEvent.click(screen.getByRole("button", { name: "Apply" }));
		await waitFor(() => expect(lastReportFilter()).toEqual(defaultIncomeExpenseFilter));
		expect(location()).toBe("/overview?tab=income-expense");
	});

	it("shows the error of the report with a retry", async () => {
		jest.spyOn(console, "error").mockImplementation(() => {});
		mockedService.getIncomeExpenseReport.mockRejectedValueOnce({
			response: { data: { detail: "The range has more than 400 days - group by a longer period." } },
		});
		renderPage("/overview?tab=income-expense&granularity=DAY");

		expect(await screen.findByText(/group by a longer period/)).toBeInTheDocument();
		fireEvent.click(screen.getByRole("button", { name: "Try again" }));
		expect(await screen.findByTestId("report-range")).toBeInTheDocument();
	});
});

describe("Financial Overview - income & expense report", () => {
	it("shows the summary, breakdowns, table, accounts and biggest expenses", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");

		expect(screen.getAllByTestId("summary-card")).toHaveLength(5);
		expect(screen.getByTestId("breakdown-expense")).toHaveTextContent("Food");
		expect(screen.getByTestId("breakdown-income")).toHaveTextContent("Salary");
		expect(screen.getByTestId("category-matrix")).toBeInTheDocument();
		expect(screen.getAllByTestId("account-row")).toHaveLength(2);
		expect(screen.getAllByTestId("top-expense")).toHaveLength(3);
	});

	it("names the account filter of the report", async () => {
		mockedService.getIncomeExpenseReport.mockResolvedValue(buildReport({ account_id: 2, include_in_reports: true }));
		renderPage("/overview?tab=income-expense&account_id=2&include_in_reports=true");
		await screen.findByTestId("report-range");

		await screen.findByText("Cash", { selector: "span" });
		expect(screen.getByText("Including categories excluded from reports")).toBeInTheDocument();
	});

	it("drills down from the summary to the transactions", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");

		fireEvent.click(screen.getByTitle("Show the expense transactions"));

		expect(await screen.findByRole("heading", { name: "All Expense" })).toBeInTheDocument();
		await screen.findAllByTestId("drilldown-row");
		expect(mockedService.getTransactions).toHaveBeenCalledWith(
			{
				flow: "EXPENSE",
				from_date: "2025-04-01",
				to_date: "2025-05-31",
				account_id: null,
				include_in_reports: false,
				title: "All Expense",
			},
			1,
			20,
			"date",
			"desc",
		);
	});

	it("drills down from a category and a sub category", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");
		const breakdown = screen.getByTestId("breakdown-expense");

		fireEvent.click(within(breakdown).getByText("Food"));
		expect(await screen.findByRole("heading", { name: "Food" })).toBeInTheDocument();
		await waitFor(() =>
			expect(mockedService.getTransactions).toHaveBeenLastCalledWith(
				expect.objectContaining({ category_id: 1, title: "Food" }),
				1,
				20,
				"date",
				"desc",
			),
		);
		fireEvent.keyDown(document.activeElement || document.body, { key: "Escape" }); // a real key press starts at the focused element
		await waitFor(() => expect(screen.queryByRole("heading", { name: "Food" })).not.toBeInTheDocument());

		// the transactions of Household without a sub category
		fireEvent.click(within(breakdown).getByRole("button", { name: "Show sub categories of Household" }));
		fireEvent.click(within(breakdown).getByText("No sub category"));
		expect(await screen.findByRole("heading", { name: "Household › No sub category" })).toBeInTheDocument();
		await waitFor(() =>
			expect(mockedService.getTransactions).toHaveBeenLastCalledWith(
				expect.objectContaining({ category_id: 2, subcategory_id: null, without_subcategory: true }),
				1,
				20,
				"date",
				"desc",
			),
		);
	});

	it("drills down from a table cell to its period", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");

		const food = within(screen.getByTestId("category-matrix")).getAllByTestId("matrix-row")[0];
		fireEvent.click(within(food).getByRole("button", { name: "₹6,000" }));

		expect(await screen.findByRole("heading", { name: "Food · May 2025" })).toBeInTheDocument();
		await waitFor(() =>
			expect(mockedService.getTransactions).toHaveBeenLastCalledWith(
				expect.objectContaining({ category_id: 1, from_date: "2025-05-01", to_date: "2025-05-31", without_subcategory: false }),
				1,
				20,
				"date",
				"desc",
			),
		);
	});

	it("drills down from an account", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");

		const cash = screen.getAllByTestId("account-row")[1];
		fireEvent.click(within(cash).getByRole("button", { name: "₹1,200" }));

		expect(await screen.findByRole("heading", { name: "Cash · Expense" })).toBeInTheDocument();
		await waitFor(() =>
			expect(mockedService.getTransactions).toHaveBeenLastCalledWith(
				expect.objectContaining({ flow: "EXPENSE", account_id: 2 }),
				1,
				20,
				"date",
				"desc",
			),
		);
	});

	it("opens the budget vs actual", async () => {
		renderPage("/overview?tab=income-expense");
		await screen.findByTestId("report-range");
		const api = jest.requireMock("../services/api").default;
		api.get.mockResolvedValue({ data: [] });

		fireEvent.click(screen.getByRole("button", { name: "Budget vs Actual" }));
		expect(await screen.findByRole("heading", { name: "Budget vs Actual" })).toBeInTheDocument();
	});
});

describe("Financial Overview - investments", () => {
	it("loads the investments when the tab is opened", async () => {
		renderPage();
		await screen.findByTestId("report-range");
		expect(mockedService.getInvestments).not.toHaveBeenCalled();

		fireEvent.click(tab("Investments"));

		expect(await screen.findByTestId("holdings-table")).toBeInTheDocument();
		expect(tab("Investments")).toHaveAttribute("aria-selected", "true");
		expect(location()).toBe("/overview?tab=investments");
		expect(screen.getByText("Portfolio value, allocation and fixed deposits - as of today")).toBeInTheDocument();
		// no date filter on this tab
		expect(screen.queryByTestId("income-expense-filter")).not.toBeInTheDocument();
		expect(mockedService.getInvestments).toHaveBeenCalledTimes(1);
		expect(mockedService.getIncomeExpenseReport).toHaveBeenCalledTimes(1);
	});

	it("keeps the investments while switching tabs and refreshes them", async () => {
		renderPage("/overview?tab=investments");
		await screen.findByTestId("holdings-table");
		expect(mockedService.getOverview).not.toHaveBeenCalled();

		fireEvent.click(tab("Loans"));
		await screen.findByTestId("loans-table");
		fireEvent.click(tab("Investments"));
		await screen.findByTestId("holdings-table");
		expect(mockedService.getInvestments).toHaveBeenCalledTimes(1);

		fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
		await waitFor(() => expect(mockedService.getInvestments).toHaveBeenCalledTimes(2));
		expect(mockedService.getLiabilities).toHaveBeenCalledTimes(1);
	});

	it("shows the error of the investments with a retry", async () => {
		jest.spyOn(console, "error").mockImplementation(() => {});
		mockedService.getInvestments.mockRejectedValueOnce(new Error("Network"));
		renderPage("/overview?tab=investments");

		expect(await screen.findByText(/Failed to load the investments/)).toBeInTheDocument();
		fireEvent.click(screen.getByRole("button", { name: "Try again" }));
		expect(await screen.findByTestId("holdings-table")).toBeInTheDocument();
	});
});

describe("Financial Overview - liabilities", () => {
	it("loads the liabilities when the tab is opened", async () => {
		renderPage();
		await screen.findByTestId("report-range");
		expect(mockedService.getLiabilities).not.toHaveBeenCalled();

		fireEvent.click(tab("Loans"));

		expect(await screen.findByTestId("loans-table")).toBeInTheDocument();
		expect(tab("Loans")).toHaveAttribute("aria-selected", "true");
		expect(location()).toBe("/overview?tab=liabilities");
		expect(screen.getByText("What you owe, what you pay and when you will be debt free - as of today")).toBeInTheDocument();
		expect(screen.queryByTestId("income-expense-filter")).not.toBeInTheDocument();
		expect(mockedService.getLiabilities).toHaveBeenCalledTimes(1);
		expect(mockedService.getInvestments).not.toHaveBeenCalled();
	});

	it("keeps the liabilities while switching tabs and refreshes them", async () => {
		renderPage("/overview?tab=liabilities");
		await screen.findByTestId("loans-table");

		fireEvent.click(tab("Investments"));
		await screen.findByTestId("holdings-table");
		fireEvent.click(tab("Loans"));
		await screen.findByTestId("loans-table");
		expect(mockedService.getLiabilities).toHaveBeenCalledTimes(1);

		fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
		await waitFor(() => expect(mockedService.getLiabilities).toHaveBeenCalledTimes(2));
		expect(mockedService.getInvestments).toHaveBeenCalledTimes(1);
	});

	it("shows the error of the liabilities with a retry", async () => {
		jest.spyOn(console, "error").mockImplementation(() => {});
		mockedService.getLiabilities.mockRejectedValueOnce(new Error("Network"));
		renderPage("/overview?tab=liabilities");

		expect(await screen.findByText(/Failed to load the liabilities/)).toBeInTheDocument();
		fireEvent.click(screen.getByRole("button", { name: "Try again" }));
		expect(await screen.findByTestId("loans-table")).toBeInTheDocument();
	});
});
