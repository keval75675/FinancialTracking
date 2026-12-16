import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import PortfolioPage from "./Portfolio";
import { financialOverviewService } from "../../services/financialOverviewService";
import { buildInvestmentOverview } from "../../test-utils/financialOverviewFixtures";
import { LocationProbe } from "../../test-utils/renderWithShell";

jest.mock("../../services/financialOverviewService", () => ({
	financialOverviewService: { getInvestments: jest.fn() },
}));

const service = financialOverviewService as jest.Mocked<typeof financialOverviewService>;

const renderPage = () =>
	render(
		<MemoryRouter initialEntries={["/portfolio"]}>
			<Routes>
				<Route
					path='/portfolio'
					element={<PortfolioPage />}
				/>
				<Route
					path='*'
					element={<LocationProbe />}
				/>
			</Routes>
		</MemoryRouter>,
	);

beforeEach(() => {
	jest.clearAllMocks();
	service.getInvestments.mockResolvedValue(buildInvestmentOverview());
});

describe("Portfolio page", () => {
	it("shows the value, invested and gain with the allocation and the holdings", async () => {
		renderPage();

		expect(screen.getByRole("heading", { name: "Portfolio", level: 1 })).toBeInTheDocument();
		const value = await screen.findByRole("group", { name: "Current value" });
		expect(value).toHaveTextContent("₹3,04,000");
		expect(screen.getByRole("group", { name: "Invested" })).toHaveTextContent("₹2,48,000");
		expect(screen.getByRole("group", { name: "Total gain" })).toHaveTextContent("+₹16,000+6.5%");
		expect(screen.getByText(/^Prices as of/)).toBeInTheDocument();

		expect(screen.getByTestId("value-by-asset")).toBeInTheDocument();
		expect(screen.getByTestId("asset-allocation")).toBeInTheDocument();
		expect(screen.getByTestId("holdings-table")).toBeInTheDocument();
		// the summary cards of the Reports tab are replaced by the hero
		expect(screen.queryAllByTestId("summary-card")).toHaveLength(0);
		expect(service.getInvestments).toHaveBeenCalledTimes(1);
	});

	it("refreshes and opens the holdings", async () => {
		renderPage();
		await screen.findByTestId("holdings-table");

		fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
		await waitFor(() => expect(service.getInvestments).toHaveBeenCalledTimes(2));

		fireEvent.click(screen.getByRole("button", { name: "Holdings" }));
		expect(await screen.findByTestId("location")).toHaveTextContent("/investment-holdings");
	});

	it("invites to add investments when there are none", async () => {
		const empty = buildInvestmentOverview();
		empty.summary = { ...empty.summary, holdings_count: 0, fixed_deposits_count: 0, provident_funds_count: 0 };
		service.getInvestments.mockResolvedValue(empty);
		renderPage();

		const none = await screen.findByTestId("no-investments");
		expect(within(none).getByRole("link", { name: "Add your holdings" })).toHaveAttribute("href", "/investment-holdings");
		expect(screen.queryByTestId("value-by-asset")).not.toBeInTheDocument();
	});
});
