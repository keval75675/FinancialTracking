import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import TrendsTab from "./TrendsTab";
import useTrends from "../../../hooks/useTrends";
import { trendsService } from "../../../services/trendsService";
import { masterDataService } from "../../../services/masterDataService";
import { rangeForPeriod } from "../../../lib/dateRanges";

jest.mock("../../../services/trendsService", () => ({
	trendsService: {
		getMonthly: jest.fn(),
		getCategoryMonthly: jest.fn(),
		getSubCategories: jest.fn(),
		getSubCategoryMonthly: jest.fn(),
		getCashFlow: jest.fn(),
	},
}));

jest.mock("../../../services/masterDataService", () => ({
	masterDataService: { getAccounts: jest.fn() },
}));

const service = trendsService as jest.Mocked<typeof trendsService>;
const master = masterDataService as jest.Mocked<typeof masterDataService>;

function Harness() {
	const trends = useTrends(true);
	return <TrendsTab trends={trends} />;
}

beforeEach(() => {
	jest.clearAllMocks();
	master.getAccounts.mockResolvedValue([{ id: 1, name: "HDFC Savings" } as any, { id: 2, name: "Cash" } as any]);
	service.getMonthly.mockResolvedValue([
		{ month: "Apr 2025", income: 100000, expense: 40000, saving: 60000 },
		{ month: "May 2025", income: 100000, expense: 70000, saving: 30000 },
	]);
	service.getCategoryMonthly.mockResolvedValue([
		{ month: "Apr 2025", month_key: "2025-04", category: "Food", category_id: 1, amount: 8000 },
		{ month: "Apr 2025", month_key: "2025-04", category: "Rent", category_id: 2, amount: 25000 },
	]);
	service.getSubCategories.mockResolvedValue([
		{ subcategory: "Groceries", amount: 6000 },
		{ subcategory: "Dining Out", amount: 2000 },
	]);
	service.getSubCategoryMonthly.mockResolvedValue([
		{ month: "2025-04", month_label: "Apr 2025", subcategory: "Groceries", subcategory_id: 1, amount: 6000 },
	]);
	service.getCashFlow.mockResolvedValue([{ date: "01-Apr-2025", inflow: 100000, outflow: 0, balance: 100000 }]);
});

describe("Reports - Trends tab", () => {
	it("loads the financial year so far for every account and shows the totals", async () => {
		render(<Harness />);

		const monthly = await screen.findByTestId("trends-monthly");
		await waitFor(() => expect(monthly).toHaveTextContent("Income ₹2,00,000"));
		expect(monthly).toHaveTextContent("Expense ₹1,10,000");
		expect(monthly).toHaveTextContent("Saving ₹90,000");

		const fy = rangeForPeriod("currentFY");
		expect(service.getMonthly).toHaveBeenCalledWith({ from_date: fy.from, to_date: fy.to, account_id: "", include_in_reports: false });
		expect(service.getCashFlow).toHaveBeenCalledTimes(1);
		expect(screen.getByRole("button", { name: /^Period: This financial year/ })).toBeInTheDocument();
	});

	it("reloads for another account and for excluded categories", async () => {
		render(<Harness />);
		await screen.findByTestId("trends-monthly");
		await waitFor(() => expect(screen.getAllByRole("option", { name: "Cash" }).length).toBe(1));

		fireEvent.change(screen.getByLabelText("Account"), { target: { value: "2" } });
		await waitFor(() => expect(service.getMonthly).toHaveBeenLastCalledWith(expect.objectContaining({ account_id: "2" })));

		fireEvent.click(screen.getByRole("checkbox", { name: "Include categories excluded from reports" }));
		await waitFor(() =>
			expect(service.getCategoryMonthly).toHaveBeenLastCalledWith(expect.objectContaining({ account_id: "2", include_in_reports: true })),
		);
	});

	it("opens the sub categories of a category and closes them again", async () => {
		render(<Harness />);
		const picker = await screen.findByRole("group", { name: "Show the sub categories of" });

		fireEvent.click(within(picker).getByRole("button", { name: "Food" }));

		const breakdown = await screen.findByTestId("trends-subcategories");
		expect(within(breakdown).getByRole("heading", { name: "Food Breakdown" })).toBeInTheDocument();
		await waitFor(() => expect(within(breakdown).getByText("Groceries")).toBeInTheDocument());
		expect(within(breakdown).getByText("75.0%")).toBeInTheDocument();
		expect(service.getSubCategories).toHaveBeenCalledWith(expect.anything(), 1);

		fireEvent.click(within(breakdown).getByRole("button", { name: "Close the breakdown" }));
		expect(screen.queryByTestId("trends-subcategories")).not.toBeInTheDocument();
	});

	it("says so when there is nothing in the period and retries a failed report", async () => {
		jest.spyOn(console, "error").mockImplementation(() => {});
		service.getMonthly.mockRejectedValueOnce(new Error("down"));
		service.getCategoryMonthly.mockResolvedValue([]);
		render(<Harness />);

		expect(await screen.findByText("Couldn't load the monthly report")).toBeInTheDocument();
		expect(await screen.findByText("No category expenses found for the selected filters.")).toBeInTheDocument();

		fireEvent.click(within(screen.getByTestId("trends-monthly")).getByRole("button", { name: "Try again" }));
		await waitFor(() => expect(screen.getByTestId("trends-monthly")).toHaveTextContent("Income ₹2,00,000"));
	});
});
