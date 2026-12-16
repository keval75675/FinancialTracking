import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import BudgetVsActualModal from "./BudgetVsActualModal";
import { budgetService } from "../../services/budgetService";
import { buildBudget, buildHistory, buildPeriod, buildReport } from "../../test-utils/budgetFixtures";
import { formatDisplayDate } from "../../utils/fixedDeposit";

jest.mock("../../services/budgetService", () => ({
	budgetService: {
		getAll: jest.fn(),
		getReport: jest.fn(),
		getHistory: jest.fn(),
	},
}));

const mockedService = budgetService as jest.Mocked<typeof budgetService>;

const household = buildBudget();
const fy = buildBudget({ id: "b-2", name: "FY 2026-27 Plan", period_type: "YEARLY", start_date: "2026-04-01", end_date: "2027-03-31" });

type Props = Partial<React.ComponentProps<typeof BudgetVsActualModal>>;

const renderModal = (props: Props = {}) => {
	const onClose = jest.fn();
	const ui = (extra: Props = {}) => (
		<MemoryRouter>
			<BudgetVsActualModal
				open
				asOf='2026-11-07'
				onClose={onClose}
				{...props}
				{...extra}
			/>
		</MemoryRouter>
	);
	const utils = render(ui());
	return { ...utils, onClose, rerenderWith: (extra: Props) => utils.rerender(ui(extra)) };
};

const notes = () => screen.getByTestId("dashboard-budget-notes");

beforeEach(() => {
	jest.clearAllMocks();
	localStorage.clear();
	mockedService.getAll.mockResolvedValue([household, fy]);
	mockedService.getReport.mockImplementation(async (id: string) =>
		buildReport({
			budget_id: id,
			period: id === "b-2" ? buildPeriod({ label: "Apr 2026 - Mar 2027", total_days: 365 }) : buildPeriod({ label: "Nov 2026" }),
		}),
	);
	mockedService.getHistory.mockResolvedValue(buildHistory());
});

describe("BudgetVsActualModal", () => {
	it("renders nothing when closed", () => {
		const { container } = renderModal({ open: false });
		expect(container).toBeEmptyDOMElement();
		expect(mockedService.getAll).not.toHaveBeenCalled();
	});

	it("loads the active budgets and shows the first one for the dashboard date", async () => {
		renderModal();

		expect(screen.getByText("Loading budgets...")).toBeInTheDocument();
		expect(await screen.findByTestId("report-period")).toHaveTextContent("Nov 2026");
		expect(mockedService.getAll).toHaveBeenCalledWith({ status: "ACTIVE" });
		expect(mockedService.getReport).toHaveBeenCalledWith("b-1", "2026-11-07");
		expect(mockedService.getHistory).toHaveBeenCalledWith("b-1", "2026-11-07");

		const select = screen.getByLabelText("Budget");
		expect(select).toHaveValue("b-1");
		expect(
			within(select)
				.getAllByRole("option")
				.map((x) => x.textContent),
		).toEqual(["Household Budget (Monthly)", "FY 2026-27 Plan (Yearly)"]);
		expect(screen.getByRole("link", { name: "Manage budgets" })).toHaveAttribute("href", "/budgets");
	});

	it("switches to another budget", async () => {
		renderModal();
		await screen.findByTestId("report-period");

		fireEvent.change(screen.getByLabelText("Budget"), { target: { value: "b-2" } });

		await waitFor(() => expect(screen.getByTestId("report-period")).toHaveTextContent("Apr 2026 - Mar 2027"));
		expect(mockedService.getReport).toHaveBeenLastCalledWith("b-2", "2026-11-07");
		// one request per budget - no extra request for the new budget with the old period
		expect(mockedService.getReport.mock.calls).toEqual([
			["b-1", "2026-11-07"],
			["b-2", "2026-11-07"],
		]);
	});

	it("lets the API pick the current period without a dashboard date", async () => {
		renderModal({ asOf: null });
		await screen.findByTestId("report-period");
		expect(mockedService.getReport).toHaveBeenCalledWith("b-1", null);
	});

	it("opens the first period of a budget that starts after the dashboard period", async () => {
		mockedService.getAll.mockResolvedValue([fy]);
		renderModal({ asOf: "2026-03-31" });
		await screen.findByTestId("report-period");

		expect(mockedService.getReport).toHaveBeenCalledWith("b-2", "2026-04-01");
		expect(notes()).toHaveTextContent(
			`This budget starts on ${formatDisplayDate("2026-04-01")}, after the dashboard period - showing its first period.`,
		);
	});

	it("opens the last period of a budget that ended before the dashboard period", async () => {
		mockedService.getAll.mockResolvedValue([fy]);
		renderModal({ asOf: "2027-06-30" });
		await screen.findByTestId("report-period");

		expect(mockedService.getReport).toHaveBeenCalledWith("b-2", "2027-03-31");
		expect(notes()).toHaveTextContent(
			`This budget ended on ${formatDisplayDate("2027-03-31")}, before the dashboard period - showing its last period.`,
		);
	});

	it("explains the account filter and refunds", async () => {
		renderModal({ accountFiltered: true });
		await screen.findByTestId("report-period");

		expect(notes()).toHaveTextContent("Budgets cover all your accounts - the account filter of the dashboard does not apply here.");
		expect(notes()).toHaveTextContent("Spent is net of refunds, the dashboard charts show spending without refunds");
		// the date is inside the budget - no period note
		expect(notes()).not.toHaveTextContent("showing its");
	});

	it("does not mention the account filter when it is not used", async () => {
		renderModal();
		await screen.findByTestId("report-period");
		expect(notes()).not.toHaveTextContent("account filter");
	});

	it("invites to create a budget when there is none", async () => {
		mockedService.getAll.mockResolvedValue([]);
		renderModal();

		expect(await screen.findByText(/No active budgets yet/)).toBeInTheDocument();
		expect(screen.getByRole("link", { name: "Create a budget" })).toHaveAttribute("href", "/budgets");
		expect(mockedService.getReport).not.toHaveBeenCalled();
	});

	it("reports a load failure", async () => {
		mockedService.getAll.mockRejectedValue(new Error("down"));
		jest.spyOn(console, "error").mockImplementation(() => {});
		renderModal();

		expect(await screen.findByText("Failed to load your budgets.")).toBeInTheDocument();
	});

	it("reloads the budgets on every open and keeps the chosen budget", async () => {
		const { rerenderWith } = renderModal();
		await screen.findByTestId("report-period");
		fireEvent.change(screen.getByLabelText("Budget"), { target: { value: "b-2" } });
		await waitFor(() => expect(mockedService.getReport).toHaveBeenLastCalledWith("b-2", "2026-11-07"));

		rerenderWith({ open: false });
		expect(screen.queryByTestId("dashboard-budget")).not.toBeInTheDocument();

		rerenderWith({ open: true });
		await waitFor(() => expect(mockedService.getAll).toHaveBeenCalledTimes(2));
		expect(await screen.findByLabelText("Budget")).toHaveValue("b-2");
	});

	it("remembers the chosen budget for the next visit", async () => {
		const view = renderModal();
		await screen.findByTestId("report-period");
		fireEvent.change(screen.getByLabelText("Budget"), { target: { value: "b-2" } });
		expect(localStorage.getItem("dashboard_budget_id")).toBe("b-2");
		view.unmount();
		mockedService.getReport.mockClear();

		// e.g. the dashboard opened again later
		renderModal();
		expect(await screen.findByLabelText("Budget")).toHaveValue("b-2");
		await waitFor(() => expect(mockedService.getReport).toHaveBeenCalledWith("b-2", "2026-11-07"));
		// never loaded the other budget first
		expect(mockedService.getReport).not.toHaveBeenCalledWith("b-1", expect.anything());
	});

	it("ignores a remembered budget that no longer exists", async () => {
		localStorage.setItem("dashboard_budget_id", "deleted-budget");
		renderModal();

		await screen.findByTestId("report-period");
		expect(screen.getByLabelText("Budget")).toHaveValue("b-1");
		expect(mockedService.getReport).toHaveBeenCalledWith("b-1", "2026-11-07");
	});

	it("falls back to the first budget when the chosen one is gone", async () => {
		const { rerenderWith } = renderModal();
		await screen.findByTestId("report-period");
		fireEvent.change(screen.getByLabelText("Budget"), { target: { value: "b-2" } });

		rerenderWith({ open: false });
		mockedService.getAll.mockResolvedValue([household]);
		rerenderWith({ open: true });

		await waitFor(() => expect(mockedService.getAll).toHaveBeenCalledTimes(2));
		await waitFor(() => expect(screen.getByLabelText("Budget")).toHaveValue("b-1"));
	});

	it("closes with Escape", async () => {
		const { onClose } = renderModal();
		await screen.findByTestId("report-period");
		fireEvent.keyDown(document.activeElement || document.body, { key: "Escape" }); // a real key press starts at the focused element
		expect(onClose).toHaveBeenCalled();
	});
});
