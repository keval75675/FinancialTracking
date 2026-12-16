import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import API from "../../services/api";
import CategoriesPage from "./CategoriesPage";
import MasterRedirect from "./MasterRedirect";
import { notify } from "../../utils/noty";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

jest.mock("../../utils/noty", () => ({
	notify: { success: jest.fn(), error: jest.fn(), info: jest.fn() },
}));

const mockedApi = API as jest.Mocked<typeof API>;

const types = [
	{ id: 1, name: "Expense", is_system: true },
	{ id: 2, name: "Income", is_system: true },
	{ id: 3, name: "Savings", is_system: false },
];
const categories = [
	{ id: 1, name: "Food", type_id: 1, type_name: "Expense", include_in_reports: true },
	{ id: 2, name: "Transfers", type_id: 1, type_name: "Expense", include_in_reports: false },
	{ id: 3, name: "Salary", type_id: 2, type_name: "Income", include_in_reports: true },
];
const subcategories = [
	{ id: 1, name: "Groceries", category_id: 1, category_name: "Food", keywords: "bigbasket, blinkit" },
	{ id: 2, name: "Dining Out", category_id: 1, category_name: "Food", keywords: "swiggy,zomato" },
	{ id: 3, name: "Monthly Salary", category_id: 3, category_name: "Salary", keywords: "" },
];
const data: Record<string, any[]> = { "/master/types": types, "/master/categories": categories, "/master/subcategories": subcategories };

let location = "";
function LocationSpy() {
	const l = useLocation();
	location = `${l.pathname}${l.search}`;
	return null;
}

const renderPage = (url = "/settings/categories") =>
	render(
		<MemoryRouter initialEntries={[url]}>
			<Routes>
				<Route
					path='/settings/categories'
					element={<CategoriesPage />}
				/>
				<Route
					path='/settings/types'
					element={<MasterRedirect />}
				/>
			</Routes>
			<LocationSpy />
		</MemoryRouter>,
	);

const menuAction = async (name: string, label: string) => {
	fireEvent.keyDown(screen.getByRole("button", { name: `Actions for ${name}` }), { key: "Enter" });
	fireEvent.click(await screen.findByRole("menuitem", { name: label }));
};

beforeEach(() => {
	jest.clearAllMocks();
	mockedApi.get.mockImplementation(async (url: string) => ({ data: data[url] || [] }));
	mockedApi.post.mockResolvedValue({ data: {} });
	mockedApi.put.mockResolvedValue({ data: {} });
	mockedApi.delete.mockResolvedValue({ data: true });
});

describe("CategoriesPage", () => {
	it("lists the categories with their type, sub category count and report flag", async () => {
		renderPage();

		const list = await screen.findByTestId("category-list");
		const rows = within(list).getAllByRole("listitem");
		expect(rows).toHaveLength(3);
		expect(rows[0]).toHaveTextContent("FoodExpense · 2 sub categories");
		expect(rows[1]).toHaveTextContent("Not included in reports");
		expect(rows[2]).toHaveTextContent("SalaryIncome · 1 sub category");
		expect(screen.getByRole("tab", { name: "Categories" })).toHaveAttribute("aria-selected", "true");
		expect(screen.getByRole("group", { name: "Categories" })).toHaveTextContent("3");
	});

	it("filters the categories by type and search", async () => {
		renderPage();
		await screen.findByTestId("category-list");

		fireEvent.click(within(screen.getByRole("group", { name: "Type" })).getByRole("button", { name: "Income (1)" }));
		expect(within(screen.getByTestId("category-list")).getAllByRole("listitem")).toHaveLength(1);

		fireEvent.click(within(screen.getByRole("group", { name: "Type" })).getByRole("button", { name: "All (3)" }));
		fireEvent.change(screen.getByLabelText("Search categories"), { target: { value: "foo" } });
		expect(within(screen.getByTestId("category-list")).getAllByRole("listitem")).toHaveLength(1);

		fireEvent.change(screen.getByLabelText("Search categories"), { target: { value: "nothing" } });
		expect(screen.getByText("Nothing matches the filter")).toBeInTheDocument();
	});

	it("adds a category - name and type are required", async () => {
		renderPage();
		await screen.findByTestId("category-list");

		fireEvent.click(screen.getByRole("button", { name: "Add Category" }));
		const form = await screen.findByTestId("category-form");
		fireEvent.click(within(form).getByRole("button", { name: "Save" }));
		expect(await screen.findByText("Category name is required")).toBeInTheDocument();
		expect(screen.getByText("Type is required")).toBeInTheDocument();
		expect(mockedApi.post).not.toHaveBeenCalled();

		fireEvent.change(within(form).getByLabelText(/^Name/), { target: { value: " Travel " } });
		fireEvent.change(within(form).getByLabelText(/^Type/), { target: { value: "1" } });
		fireEvent.click(screen.getByRole("switch", { name: /Include in reports/ }));
		fireEvent.click(screen.getByRole("button", { name: "Save" }));

		await waitFor(() =>
			expect(mockedApi.post).toHaveBeenCalledWith("/master/categories", { name: "Travel", type_id: 1, include_in_reports: false }),
		);
		await waitFor(() => expect(screen.queryByTestId("category-form")).not.toBeInTheDocument());
		expect(notify.success).toHaveBeenCalledWith("Category added");
	});

	it("edits a category", async () => {
		renderPage();
		await screen.findByTestId("category-list");

		await menuAction("Food", "Edit Food");
		expect(screen.getByRole("heading", { name: "Edit Category" })).toBeInTheDocument();
		expect(screen.getByLabelText(/^Name/)).toHaveValue("Food");
		fireEvent.change(screen.getByLabelText(/^Name/), { target: { value: "Food & Dining" } });
		fireEvent.click(screen.getByRole("button", { name: "Save" }));

		await waitFor(() =>
			expect(mockedApi.put).toHaveBeenCalledWith("/master/categories/1", {
				id: 1,
				name: "Food & Dining",
				type_id: 1,
				include_in_reports: true,
			}),
		);
	});

	it("deletes a category after the confirmation and shows why it failed", async () => {
		mockedApi.delete.mockRejectedValueOnce({ response: { data: { detail: "Category is in use" } } });
		renderPage();
		await screen.findByTestId("category-list");

		await menuAction("Food", "Delete Food");
		const dialog = screen.getByRole("alertdialog");
		expect(dialog).toHaveTextContent('Are you sure you want to delete "Food"?');
		expect(dialog).toHaveTextContent("It still has 2 sub categories");
		fireEvent.click(screen.getByRole("button", { name: "Yes, Delete" }));

		await waitFor(() => expect(mockedApi.delete).toHaveBeenCalledWith("/master/categories/1"));
		expect(notify.error).toHaveBeenCalledWith("Category is in use");
		// stays open to try again / cancel
		expect(screen.getByRole("alertdialog")).toBeInTheDocument();
		fireEvent.click(screen.getByRole("button", { name: "Keep It" }));
		await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
	});

	it("opens the sub categories of a category", async () => {
		renderPage();
		await screen.findByTestId("category-list");

		await menuAction("Food", "Sub categories of Food");

		expect(location).toBe("/settings/categories?tab=subcategories&category=1");
		const list = await screen.findByTestId("subcategory-list");
		expect(within(list).getAllByRole("listitem")).toHaveLength(2);
		expect(screen.getByLabelText("Category")).toHaveValue("1");
		expect(list).toHaveTextContent("bigbasket");

		fireEvent.change(screen.getByLabelText("Category"), { target: { value: "" } });
		expect(within(screen.getByTestId("subcategory-list")).getAllByRole("listitem")).toHaveLength(3);
	});

	it("searches sub categories by keyword and adds one to a category", async () => {
		renderPage("/settings/categories?tab=subcategories");
		await screen.findByTestId("subcategory-list");

		fireEvent.change(screen.getByLabelText("Search sub categories"), { target: { value: "zomato" } });
		expect(within(screen.getByTestId("subcategory-list")).getAllByRole("listitem")).toHaveLength(1);
		expect(screen.getByText("Dining Out")).toBeInTheDocument();

		fireEvent.click(screen.getByRole("button", { name: "Add Sub Category" }));
		const form = await screen.findByTestId("subcategory-form");
		fireEvent.change(within(form).getByLabelText(/^Name/), { target: { value: "Snacks" } });
		fireEvent.change(within(form).getByLabelText(/^Category/), { target: { value: "1" } });
		fireEvent.change(within(form).getByLabelText("Keywords"), { target: { value: "chai, samosa" } });
		fireEvent.click(screen.getByRole("button", { name: "Save" }));

		await waitFor(() =>
			expect(mockedApi.post).toHaveBeenCalledWith("/master/subcategories", { name: "Snacks", category_id: 1, keywords: "chai, samosa" }),
		);
	});

	it("shows system types as locked and edits own types", async () => {
		renderPage("/settings/types");

		const list = await screen.findByTestId("type-list");
		expect(location).toBe("/settings/categories?tab=types");
		expect(screen.getByRole("tab", { name: "Types" })).toHaveAttribute("aria-selected", "true");
		const rows = within(list).getAllByRole("listitem");
		expect(rows[0]).toHaveTextContent("Expense2 categoriesSystem");
		expect(screen.queryByRole("button", { name: "Actions for Expense" })).not.toBeInTheDocument();

		await menuAction("Savings", "Edit Savings");
		fireEvent.change(screen.getByLabelText(/^Name/), { target: { value: "Investments" } });
		fireEvent.click(screen.getByRole("button", { name: "Save" }));
		await waitFor(() => expect(mockedApi.put).toHaveBeenCalledWith("/master/types/3", { id: 3, name: "Investments" }));
		expect(notify.success).toHaveBeenCalledWith("Type updated");
	});

	it("switches tabs with the tab bar", async () => {
		renderPage();
		await screen.findByTestId("category-list");

		fireEvent.click(screen.getByRole("tab", { name: "Sub categories" }));
		expect(await screen.findByTestId("subcategory-list")).toBeInTheDocument();
		expect(location).toBe("/settings/categories?tab=subcategories");
		expect(screen.getByRole("button", { name: "Add Sub Category" })).toBeInTheDocument();
	});
});
