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

describe("Liability tracking - navigation", () => {
	it("links to the liabilities page from the Money menu, right after Budgets", () => {
		render(
			<MemoryRouter initialEntries={["/liabilities"]}>
				<Sidebar />
			</MemoryRouter>,
		);

		const link = screen.getByRole("link", { name: "Liabilities" });
		expect(link).toHaveAttribute("href", "/liabilities");
		// active route is highlighted
		expect(link).toHaveClass("bg-blue-600");

		const money = screen.getAllByRole("link").map((x) => x.textContent);
		expect(money.indexOf("Liabilities")).toBe(money.indexOf("Budgets") + 1);
	});

	it("shows the page title in the navbar", () => {
		render(
			<MemoryRouter initialEntries={["/liabilities"]}>
				<Navbar />
			</MemoryRouter>,
		);
		expect(screen.getByRole("heading", { name: "Liabilities" })).toBeInTheDocument();
	});

	it("the liabilities route requires a login", () => {
		window.history.pushState({}, "", "/liabilities");
		render(<App />);
		expect(window.location.pathname).toBe("/login");
	});

	it("renders the liabilities page when logged in", async () => {
		api.get.mockImplementation((url: string) =>
			Promise.resolve({ data: url.startsWith("/liabilities/summary") ? { by_type: [], total_outstanding: 0 } : [] }),
		);
		localStorage.setItem("token", "test-token");
		window.history.pushState({}, "", "/liabilities");
		render(<App />);

		expect(await screen.findByRole("heading", { name: "Liabilities", level: 1 })).toBeInTheDocument();
		expect(await screen.findByText(/No liabilities yet/)).toBeInTheDocument();
		expect(api.get).toHaveBeenCalledWith("/liabilities");
		expect(api.get).toHaveBeenCalledWith("/liabilities/summary");
	});
});
