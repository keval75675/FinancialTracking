import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import InvestmentAccountsPage from "./InvestmentAccounts";
import { investmentAccountService } from "../../services/investmentAccountService";
import { notify } from "../../utils/noty";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

jest.mock("../../services/investmentAccountService", () => ({
	investmentAccountService: { getAll: jest.fn(), create: jest.fn(), update: jest.fn(), delete: jest.fn() },
}));

jest.mock("../../utils/noty", () => ({
	notify: { success: jest.fn(), error: jest.fn(), info: jest.fn() },
}));

const service = investmentAccountService as jest.Mocked<typeof investmentAccountService>;

const accounts = [
	{ id: "a1", name: "Zerodha", account_type: "STOCK", provider_name: "Zerodha", account_number: "AB1234" },
	{ id: "a2", name: "PPFAS Folio", account_type: "MF", provider_name: "PPFAS", account_number: "F-991", notes: "Family folio" },
	{ id: "a3", name: "SBI PPF", account_type: "PPF", provider_name: "SBI" },
];

const renderPage = () =>
	render(
		<MemoryRouter>
			<InvestmentAccountsPage />
		</MemoryRouter>,
	);

const menuAction = async (name: string, label: string) => {
	fireEvent.keyDown(screen.getByRole("button", { name: `Actions for ${name}` }), { key: "Enter" });
	fireEvent.click(await screen.findByRole("menuitem", { name: `${label} ${name}` }));
};

beforeEach(() => {
	jest.clearAllMocks();
	service.getAll.mockResolvedValue(accounts);
	service.create.mockResolvedValue(accounts[0]);
	service.update.mockResolvedValue(accounts[0]);
	service.delete.mockResolvedValue(undefined);
});

describe("InvestmentAccountsPage", () => {
	it("lists the accounts by name with their type, provider and number", async () => {
		renderPage();

		const list = await screen.findByTestId("investment-account-list");
		const rows = within(list).getAllByRole("listitem");
		expect(rows[0]).toHaveTextContent(/^PPFAS Folio/);
		expect(rows[1]).toHaveTextContent(/^SBI PPF/);
		expect(rows[2]).toHaveTextContent(/^Zerodha/);
		expect(rows[0]).toHaveTextContent("Mutual Fund · PPFAS · F-991");
		expect(rows[2]).toHaveTextContent("Stock · Zerodha · AB1234");
		expect(screen.getByRole("group", { name: "Accounts" })).toHaveTextContent("3");
	});

	it("filters by type and search", async () => {
		renderPage();
		await screen.findByTestId("investment-account-list");

		fireEvent.click(within(screen.getByRole("group", { name: "Account type" })).getByRole("button", { name: "PPF (1)" }));
		expect(within(screen.getByTestId("investment-account-list")).getAllByRole("listitem")).toHaveLength(1);

		fireEvent.click(within(screen.getByRole("group", { name: "Account type" })).getByRole("button", { name: "All (3)" }));
		fireEvent.change(screen.getByLabelText("Search investment accounts"), { target: { value: "ab12" } });
		expect(within(screen.getByTestId("investment-account-list")).getAllByRole("listitem")).toHaveLength(1);
		expect(screen.getByText("Zerodha", { selector: ".font-semibold" })).toBeInTheDocument();
	});

	it("adds an account - name and type are required", async () => {
		renderPage();
		await screen.findByTestId("investment-account-list");

		fireEvent.click(screen.getByRole("button", { name: "Add Account" }));
		const form = await screen.findByTestId("investment-account-form");
		fireEvent.click(within(form).getByRole("button", { name: "Save" }));
		expect(await within(form).findByText("Account name is required")).toBeInTheDocument();
		expect(within(form).getByText("Account type is required")).toBeInTheDocument();

		fireEvent.change(within(form).getByLabelText(/^Account Name/), { target: { value: "Groww" } });
		fireEvent.change(within(form).getByLabelText(/^Account Type/), { target: { value: "MF" } });
		fireEvent.click(within(form).getByRole("button", { name: "Save" }));

		await waitFor(() => expect(service.create).toHaveBeenCalledWith(expect.objectContaining({ name: "Groww", account_type: "MF" })));
		await waitFor(() => expect(screen.queryByTestId("investment-account-form")).not.toBeInTheDocument());
		expect(notify.success).toHaveBeenCalledWith("Investment account added");
	});

	it("keeps the form open when the save fails", async () => {
		service.update.mockRejectedValue({ response: { data: { detail: "Name already used" } } });
		jest.spyOn(console, "error").mockImplementation(() => {});
		renderPage();
		await screen.findByTestId("investment-account-list");

		await menuAction("Zerodha", "Edit");
		const form = screen.getByTestId("investment-account-form");
		expect(within(form).getByLabelText(/^Account Name/)).toHaveValue("Zerodha");
		fireEvent.click(within(form).getByRole("button", { name: "Update" }));

		await waitFor(() => expect(notify.error).toHaveBeenCalledWith("Name already used"));
		expect(service.update).toHaveBeenCalledWith("a1", expect.objectContaining({ name: "Zerodha", account_type: "STOCK" }));
		expect(screen.getByTestId("investment-account-form")).toBeInTheDocument();
	});

	it("deletes after the confirmation", async () => {
		renderPage();
		await screen.findByTestId("investment-account-list");

		await menuAction("SBI PPF", "Delete");
		expect(screen.getByRole("alertdialog")).toHaveTextContent('Are you sure you want to delete "SBI PPF"?');
		fireEvent.click(screen.getByRole("button", { name: "Yes, Delete" }));

		await waitFor(() => expect(service.delete).toHaveBeenCalledWith("a3"));
		expect(notify.success).toHaveBeenCalledWith("SBI PPF deleted");
		await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
	});

	it("invites to add the first account", async () => {
		service.getAll.mockResolvedValue([]);
		renderPage();
		expect(await screen.findByText("No investment accounts yet")).toBeInTheDocument();
	});
});
