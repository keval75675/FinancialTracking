import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";
import Navbar from "./Navbar";
import App from "../../App";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

const api = jest.requireMock("../../services/api").default;

afterEach(() => {
	localStorage.clear();
});

describe("Budget planning - navigation", () => {
	it("links to the budgets page from the Money menu, right after Recurring", () => {
		render(
			<MemoryRouter initialEntries={["/budgets"]}>
				<Sidebar />
			</MemoryRouter>,
		);

		const link = screen.getByRole("link", { name: "Budgets" });
		expect(link).toHaveAttribute("href", "/budgets");
		// active route is highlighted
		expect(link).toHaveClass("bg-blue-600");

		const money = screen.getAllByRole("link").map((x) => x.textContent);
		expect(money.indexOf("Budgets")).toBe(money.indexOf("Recurring") + 1);
	});

	it("shows the page title in the navbar", () => {
		render(
			<MemoryRouter initialEntries={["/budgets"]}>
				<Navbar />
			</MemoryRouter>,
		);
		expect(screen.getByRole("heading", { name: "Budget Planning" })).toBeInTheDocument();
	});

	it("the budgets route requires a login", () => {
		window.history.pushState({}, "", "/budgets");
		render(<App />);
		expect(window.location.pathname).toBe("/login");
	});

	it("renders the budgets page when logged in", async () => {
		api.get.mockResolvedValue({ data: [] });
		localStorage.setItem("token", "test-token");
		window.history.pushState({}, "", "/budgets");
		render(<App />);

		expect(await screen.findByRole("heading", { name: "Budget Planning", level: 1 })).toBeInTheDocument();
		expect(await screen.findByText(/No budgets yet/)).toBeInTheDocument();
		expect(api.get).toHaveBeenCalledWith("/budgets");
		expect(api.get).toHaveBeenCalledWith("/master/categories");
		expect(api.get).toHaveBeenCalledWith("/master/subcategories");
	});
});
