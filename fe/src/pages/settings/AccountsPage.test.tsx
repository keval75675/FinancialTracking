import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import API from "../../services/api";
import AccountsPage from "./AccountsPage";
import { notify } from "../../utils/noty";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

jest.mock("../../utils/noty", () => ({
	notify: { success: jest.fn(), error: jest.fn(), info: jest.fn() },
}));

const mockedApi = API as jest.Mocked<typeof API>;

const accounts = [
	{ id: 1, name: "HDFC Savings", opening_balance: 20000, current_balance: 85000 },
	{ id: 2, name: "Cash", opening_balance: 1000, current_balance: 500 },
	{ id: 3, name: "ICICI Credit Card", opening_balance: 0, current_balance: -12000 },
];

const renderPage = () =>
	render(
		<MemoryRouter>
			<AccountsPage />
		</MemoryRouter>,
	);

const menuAction = async (name: string, label: string) => {
	fireEvent.keyDown(screen.getByRole("button", { name: `Actions for ${name}` }), { key: "Enter" });
	fireEvent.click(await screen.findByRole("menuitem", { name: label }));
};

beforeEach(() => {
	jest.clearAllMocks();
	mockedApi.get.mockResolvedValue({ data: accounts });
	mockedApi.post.mockResolvedValue({ data: {} });
	mockedApi.put.mockResolvedValue({ data: {} });
	mockedApi.delete.mockResolvedValue({ data: true });
});

describe("AccountsPage", () => {
	it("shows every account as a card, sorted by name, with the totals on top", async () => {
		renderPage();

		const cards = await screen.findAllByTestId("account-card");
		expect(cards.map((c) => within(c).getByRole("heading").textContent)).toEqual(["Cash", "HDFC Savings", "ICICI Credit Card"]);
		expect(within(cards[1]).getByTestId("account-balance")).toHaveTextContent("₹85,000");
		expect(cards[1]).toHaveTextContent("+₹65,000");
		expect(within(cards[2]).getByTestId("account-balance")).toHaveTextContent("−₹12,000");
		expect(screen.getByRole("group", { name: "Total balance" })).toHaveTextContent("₹73,500");
		expect(screen.getByRole("group", { name: "Accounts" })).toHaveTextContent("3");
		expect(mockedApi.get).toHaveBeenCalledWith("/master/accounts");
	});

	it("searches the accounts", async () => {
		renderPage();
		await screen.findAllByTestId("account-card");

		fireEvent.change(screen.getByLabelText("Search accounts"), { target: { value: "hdfc" } });
		expect(screen.getAllByTestId("account-card")).toHaveLength(1);
		fireEvent.change(screen.getByLabelText("Search accounts"), { target: { value: "zzz" } });
		expect(screen.getByText("No accounts match your search")).toBeInTheDocument();
	});

	it("adds an account - the name is required", async () => {
		renderPage();
		await screen.findAllByTestId("account-card");

		fireEvent.click(screen.getByRole("button", { name: "Add Account" }));
		const form = await screen.findByTestId("account-form");
		fireEvent.click(within(form).getByRole("button", { name: "Save" }));
		expect(await within(form).findByText("Account name is required")).toBeInTheDocument();
		expect(mockedApi.post).not.toHaveBeenCalled();

		fireEvent.change(within(form).getByLabelText(/^Name/), { target: { value: "SBI Salary" } });
		fireEvent.change(within(form).getByLabelText("Opening Balance"), { target: { value: "1500.50" } });
		fireEvent.change(within(form).getByLabelText("Current Balance"), { target: { value: "1500.50" } });
		fireEvent.click(within(form).getByRole("button", { name: "Save" }));

		await waitFor(() =>
			expect(mockedApi.post).toHaveBeenCalledWith("/master/accounts", { name: "SBI Salary", opening_balance: 1500.5, current_balance: 1500.5 }),
		);
		await waitFor(() => expect(screen.queryByTestId("account-form")).not.toBeInTheDocument());
		expect(notify.success).toHaveBeenCalledWith("Account added");
		expect(mockedApi.get).toHaveBeenCalledTimes(2);
	});

	it("edits an account", async () => {
		renderPage();
		await screen.findAllByTestId("account-card");

		await menuAction("Cash", "Edit Cash");
		const form = screen.getByTestId("account-form");
		expect(within(form).getByRole("heading", { name: "Edit Account" })).toBeInTheDocument();
		expect(within(form).getByLabelText(/^Name/)).toHaveValue("Cash");
		fireEvent.change(within(form).getByLabelText(/^Name/), { target: { value: "Cash in hand" } });
		fireEvent.click(within(form).getByRole("button", { name: "Save" }));

		await waitFor(() =>
			expect(mockedApi.put).toHaveBeenCalledWith("/master/accounts/2", {
				id: 2,
				name: "Cash in hand",
				opening_balance: 1000,
				current_balance: 500,
			}),
		);
	});

	it("deletes an account after the confirmation", async () => {
		renderPage();
		await screen.findAllByTestId("account-card");

		await menuAction("Cash", "Delete Cash");
		expect(screen.getByRole("alertdialog")).toHaveTextContent('Are you sure you want to delete "Cash" with a balance of ₹500?');
		fireEvent.click(screen.getByRole("button", { name: "Yes, Delete" }));

		await waitFor(() => expect(mockedApi.delete).toHaveBeenCalledWith("/master/accounts/2"));
		await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
		expect(notify.success).toHaveBeenCalledWith("Account deleted");
	});

	it("invites to add the first account", async () => {
		mockedApi.get.mockResolvedValue({ data: [] });
		renderPage();

		expect(await screen.findByText("No accounts yet")).toBeInTheDocument();
	});

	it("offers a retry when the list cannot be loaded", async () => {
		mockedApi.get.mockRejectedValueOnce(new Error("offline"));
		renderPage();

		expect(await screen.findByText("Could not load the account list.")).toBeInTheDocument();
		fireEvent.click(screen.getByRole("button", { name: "Try again" }));
		expect(await screen.findAllByTestId("account-card")).toHaveLength(3);
	});
});
