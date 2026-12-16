import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import OverviewTab from "./OverviewTab";
import { buildOverview, dec } from "../../../test-utils/financialOverviewFixtures";
import { formatDisplayDate } from "../../../utils/fixedDeposit";
import { FinancialOverview } from "../../../models/financialOverview";

const renderTab = (data: FinancialOverview | null = buildOverview(), props: Partial<React.ComponentProps<typeof OverviewTab>> = {}) => {
	const onOpenPeriod = jest.fn();
	const onRetry = jest.fn();
	render(
		<MemoryRouter>
			<OverviewTab
				loading={false}
				data={data}
				error=''
				onRetry={onRetry}
				onOpenPeriod={onOpenPeriod}
				{...props}
			/>
		</MemoryRouter>,
	);
	return { onOpenPeriod, onRetry };
};

describe("OverviewTab - net worth", () => {
	it("shows the net worth with assets and liabilities", () => {
		renderTab();

		// negative net worth in red, with the sign in front
		const value = screen.getByTestId("net-worth-value");
		expect(value).toHaveTextContent("- ₹ 8,21,500.00");
		expect(value).toHaveClass("text-rose-600");
		expect(screen.getByTestId("total-assets")).toHaveTextContent("₹ 1,78,500.00");
		expect(screen.getByTestId("total-liabilities")).toHaveTextContent("₹ 10,00,000.00");
		expect(screen.getByText(new RegExp(`investment prices as of ${formatDisplayDate("2025-11-10")}`))).toBeInTheDocument();
	});

	it("lists the assets with links to their pages", () => {
		renderTab();

		const segments = screen.getAllByTestId("net-worth-segment");
		expect(segments.map((x) => within(x).getByRole("link").textContent)).toEqual(["Bank Accounts", "Mutual Funds", "Stocks", "Fixed Deposits"]);
		expect(within(segments[0]).getByText("3 accounts")).toBeInTheDocument();
		expect(within(segments[3]).getByText("1 deposit")).toBeInTheDocument();
		// bank accounts -> the accounts page, investments -> the Investments tab
		expect(within(segments[0]).getByRole("link")).toHaveAttribute("href", "/settings/accounts");
		expect(within(segments[1]).getByRole("link")).toHaveAttribute("href", "/overview?tab=investments");
		expect(within(segments[3]).getByRole("link")).toHaveAttribute("href", "/overview?tab=investments");
	});

	it("shows gold and saving schemes as assets of their own", () => {
		const data = buildOverview();
		data.net_worth.components = [
			...data.net_worth.components,
			{ component: "GOLD", amount: dec("125000.00"), count: 2, share_percentage: dec("8.00") },
			{ component: "SAVING_SCHEMES", amount: dec("1210000.00"), count: 2, share_percentage: dec("75.00") },
		];
		renderTab(data);

		const segments = screen.getAllByTestId("net-worth-segment");
		expect(segments.map((x) => within(x).getByRole("link").textContent)).toEqual([
			"Bank Accounts",
			"Mutual Funds",
			"Stocks",
			"Fixed Deposits",
			"Gold",
			"Saving Schemes",
		]);
		expect(segments[4]).toHaveTextContent("₹ 1,25,000.00");
		expect(within(segments[4]).getByText("2 holdings")).toBeInTheDocument();
		expect(within(segments[5]).getByText("2 schemes")).toBeInTheDocument();
		expect(within(segments[5]).getByRole("link")).toHaveAttribute("href", "/overview?tab=investments");
	});

	it("shows the bank accounts on request", () => {
		renderTab();

		expect(screen.queryByTestId("bank-accounts")).not.toBeInTheDocument();
		fireEvent.click(screen.getByRole("button", { name: "Show accounts" }));

		const accounts = screen.getByTestId("bank-accounts");
		expect(
			within(accounts)
				.getAllByRole("listitem")
				.map((x) => x.textContent),
		).toEqual(["Cash₹ 500.00", "Credit Card- ₹ 2,000.00", "HDFC Savings₹ 10,000.00"]);
		fireEvent.click(screen.getByRole("button", { name: "Hide accounts" }));
		expect(screen.queryByTestId("bank-accounts")).not.toBeInTheDocument();
	});

	it("lists the outstanding liabilities by type", () => {
		renderTab();

		const liabilities = screen.getAllByTestId("net-worth-liability");
		expect(liabilities).toHaveLength(1);
		expect(liabilities[0]).toHaveTextContent("Home Loan");
		expect(liabilities[0]).toHaveTextContent("₹ 10,00,000.00");
		expect(screen.getByRole("link", { name: "View liabilities" })).toHaveAttribute("href", "/overview?tab=liabilities");
	});

	it("has no liability section without liabilities", () => {
		const data = buildOverview();
		data.net_worth.liabilities = [];
		data.net_worth.prices_as_of = null;
		renderTab(data);

		expect(screen.queryByTestId("net-worth-liability")).not.toBeInTheDocument();
		expect(screen.queryByText(/investment prices as of/)).not.toBeInTheDocument();
	});
});

describe("OverviewTab - cash flow", () => {
	it("shows this month and the financial year with their change", () => {
		renderTab();

		const [month, fy] = screen.getAllByTestId("cash-flow-card");
		expect(within(month).getByRole("heading", { name: "This Month" })).toBeInTheDocument();
		expect(within(fy).getByRole("heading", { name: "Financial Year to Date" })).toBeInTheDocument();

		expect(month).toHaveTextContent("₹ 50,000.00");
		expect(month).toHaveTextContent("₹ 12,000.00");
		expect(month).toHaveTextContent("76%");
		// expense went down 3,000 - good
		const changes = within(month).getAllByTestId("change-indicator");
		expect(changes.map((x) => [x.textContent, x.dataset.tone])).toEqual([
			["No change", "neutral"],
			["- ₹ 3,000.00 (-20%)", "good"],
			["+ ₹ 3,000.00 (+8.6%)", "good"],
		]);
		expect(month).toHaveTextContent("+ 6 pts");
		expect(month).toHaveTextContent(`vs ${formatDisplayDate("2025-10-01")} - ${formatDisplayDate("2025-10-15")}`);
	});

	it("opens the period in the Income & Expense tab", () => {
		const { onOpenPeriod } = renderTab();

		const [month, fy] = screen.getAllByTestId("cash-flow-card");
		fireEvent.click(within(month).getByRole("button", { name: /View details/ }));
		expect(onOpenPeriod).toHaveBeenCalledWith("THIS_MONTH");
		fireEvent.click(within(fy).getByRole("button", { name: /View details/ }));
		expect(onOpenPeriod).toHaveBeenCalledWith("FY_TO_DATE");
	});

	it("shows no change without a comparison and a dash without income", () => {
		const data = buildOverview();
		data.cash_flow = [
			{
				...data.cash_flow[0],
				comparison: null,
				summary: { ...data.cash_flow[0].summary, income: dec("0.00"), savings: dec("-12000.00"), savings_rate: null },
			},
		];
		renderTab(data);

		const card = screen.getByTestId("cash-flow-card");
		expect(within(card).queryByTestId("change-indicator")).not.toBeInTheDocument();
		expect(card).toHaveTextContent("- ₹ 12,000.00");
		expect(card).toHaveTextContent("Savings rate-");
	});
});

describe("OverviewTab - attention and upcoming", () => {
	it("lists what needs attention, most important first", () => {
		renderTab();

		const items = screen.getAllByTestId("attention-item");
		expect(items.map((x) => x.dataset.type)).toEqual(["OVERDUE_EMI", "FD_MATURING_SOON"]);
		expect(items[0]).toHaveTextContent("SBI Home Loan: 2 EMIs overdue");
		expect(items[0]).toHaveClass("bg-rose-50");
		expect(items[1]).toHaveTextContent("SBI 1 Year FD matures in 10 days");
		expect(within(items[0]).getByRole("link", { name: "View" })).toHaveAttribute("href", "/liabilities");
		expect(within(items[1]).getByRole("link", { name: "View" })).toHaveAttribute("href", "/fixed-deposits");
	});

	it("says so when nothing needs attention", () => {
		renderTab(buildOverview({ attention: [], upcoming: [] }));

		expect(screen.getByText("All good - nothing needs your attention.")).toBeInTheDocument();
		expect(screen.getByText("No EMIs or FD maturities in the next 30 days.")).toBeInTheDocument();
	});

	it("lists the upcoming EMIs and FD maturities", () => {
		renderTab();

		const items = screen.getAllByTestId("upcoming-item");
		expect(items).toHaveLength(2);
		expect(items[0]).toHaveTextContent("HDFC Car Loan");
		expect(items[0]).toHaveTextContent(`EMI · ${formatDisplayDate("2025-11-20")} (in 5 days)`);
		expect(items[0]).toHaveTextContent("Auto-pay");
		expect(items[0]).toHaveTextContent("₹ 12,500.00");
		expect(within(items[0]).getByRole("link")).toHaveAttribute("href", "/liabilities");
		expect(items[1]).toHaveTextContent("FD maturity");
		expect(items[1]).not.toHaveTextContent("Auto-pay");
		expect(within(items[1]).getByRole("link")).toHaveAttribute("href", "/fixed-deposits");
	});
});

describe("OverviewTab - states", () => {
	it("shows loading before the data", () => {
		renderTab(null, { loading: true });
		expect(screen.getByText("Loading overview...")).toBeInTheDocument();
	});

	it("shows the error with a retry", () => {
		const { onRetry } = renderTab(null, { error: "Failed to load the overview" });
		expect(screen.getByText(/Failed to load the overview/)).toBeInTheDocument();
		fireEvent.click(screen.getByRole("button", { name: "Try again" }));
		expect(onRetry).toHaveBeenCalled();
	});

	it("keeps the data on screen while reloading", () => {
		renderTab(buildOverview(), { loading: true });
		expect(screen.queryByText("Loading overview...")).not.toBeInTheDocument();
		expect(screen.getByTestId("net-worth-card")).toBeInTheDocument();
	});
});
