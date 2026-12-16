import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";
import Navbar from "./Navbar";
import App from "../../App";
import { buildPfSummary } from "../../test-utils/providentFundFixtures";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

const api = jest.requireMock("../../services/api").default;

afterEach(() => {
	localStorage.clear();
});

describe("Provident funds - navigation", () => {
	it("links to the provident funds from the Investments menu, right after Fixed Deposits", () => {
		render(
			<MemoryRouter initialEntries={["/provident-funds"]}>
				<Sidebar />
			</MemoryRouter>,
		);

		const link = screen.getByRole("link", { name: "PF / PPF" });
		expect(link).toHaveAttribute("href", "/provident-funds");
		// active route is highlighted
		expect(link).toHaveClass("bg-blue-600");

		const links = screen.getAllByRole("link").map((x) => x.textContent);
		expect(links.indexOf("PF / PPF")).toBe(links.indexOf("Fixed Deposits") + 1);
	});

	it("shows the page title in the navbar", () => {
		render(
			<MemoryRouter initialEntries={["/provident-funds"]}>
				<Navbar />
			</MemoryRouter>,
		);
		expect(screen.getByRole("heading", { name: "Provident Funds" })).toBeInTheDocument();
	});

	it("the provident funds route requires a login", () => {
		window.history.pushState({}, "", "/provident-funds");
		render(<App />);
		expect(window.location.pathname).toBe("/login");
	});

	it("renders the provident funds page when logged in", async () => {
		api.get.mockImplementation((url: string) =>
			Promise.resolve({ data: url.startsWith("/provident-funds/summary") ? buildPfSummary({ total_count: 0 }) : [] }),
		);
		localStorage.setItem("token", "test-token");
		window.history.pushState({}, "", "/provident-funds");
		render(<App />);

		expect(await screen.findByRole("heading", { name: "Provident Funds", level: 1 })).toBeInTheDocument();
		expect(await screen.findByText("Track your EPF and PPF")).toBeInTheDocument();
		expect(api.get).toHaveBeenCalledWith("/provident-funds");
		expect(api.get).toHaveBeenCalledWith("/provident-funds/summary");
		expect(api.get).toHaveBeenCalledWith("/investment-accounts");
	});
});
