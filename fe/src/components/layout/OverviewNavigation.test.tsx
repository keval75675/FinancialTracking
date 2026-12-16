import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";
import Navbar from "./Navbar";
import App from "../../App";
import { buildOverview } from "../../test-utils/financialOverviewFixtures";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

const api = jest.requireMock("../../services/api").default;

afterEach(() => {
	localStorage.clear();
});

describe("Financial Overview - navigation", () => {
	it("links to the financial overview from the Money menu, right after the Dashboard", () => {
		render(
			<MemoryRouter initialEntries={["/overview"]}>
				<Sidebar />
			</MemoryRouter>,
		);

		const link = screen.getByRole("link", { name: "Financial Overview" });
		expect(link).toHaveAttribute("href", "/overview");
		// active route is highlighted
		expect(link).toHaveClass("bg-blue-600");

		const money = screen.getAllByRole("link").map((x) => x.textContent);
		expect(money.indexOf("Financial Overview")).toBe(money.indexOf("Dashboard") + 1);
	});

	it("keeps the old dashboard", () => {
		render(
			<MemoryRouter initialEntries={["/"]}>
				<Sidebar />
			</MemoryRouter>,
		);

		expect(screen.getAllByRole("link", { name: "Dashboard" })[0]).toHaveAttribute("href", "/");
		expect(screen.getByRole("link", { name: "Financial Overview" })).not.toHaveClass("bg-blue-600");
	});

	it("shows the page title in the navbar", () => {
		render(
			<MemoryRouter initialEntries={["/overview"]}>
				<Navbar />
			</MemoryRouter>,
		);
		expect(screen.getByRole("heading", { name: "Financial Overview" })).toBeInTheDocument();
	});

	it("the overview route requires a login", () => {
		window.history.pushState({}, "", "/overview");
		render(<App />);
		expect(window.location.pathname).toBe("/login");
	});

	it("renders the financial overview when logged in", async () => {
		api.get.mockImplementation(async (url: string) => (url === "/financial-overview" ? { data: buildOverview() } : { data: [] }));
		localStorage.setItem("token", "test-token");
		window.history.pushState({}, "", "/overview");
		render(<App />);

		expect(await screen.findByRole("heading", { name: "Financial Overview", level: 2 })).toBeInTheDocument();
		expect(await screen.findByTestId("net-worth-card")).toBeInTheDocument();
		expect(api.get).toHaveBeenCalledWith("/financial-overview");
	});
});
