import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";
import App from "../../App";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

const api = jest.requireMock("../../services/api").default;

const renderSidebar = (path: string) =>
	render(
		<MemoryRouter initialEntries={[path]}>
			<Sidebar />
		</MemoryRouter>,
	);

/** Links of the Investments menu */
const investmentLinks = () => {
	const heading = screen.getByText("Investments", { selector: "div" });
	return within(heading.parentElement as HTMLElement).getAllByRole("link");
};

afterEach(() => {
	localStorage.clear();
});

describe("Investments - navigation", () => {
	it("links to pages that exist only", () => {
		renderSidebar("/investment-holdings");

		expect(investmentLinks().map((x) => [x.textContent, x.getAttribute("href")])).toEqual([
			["Dashboard", "/overview?tab=investments"],
			["Investment Accounts", "/investment-accounts"],
			["Investment Master", "/investments"],
			["Holdings", "/investment-holdings"],
			["Fixed Deposits", "/fixed-deposits"],
			["PF / PPF", "/provident-funds"],
		]);
		// no page behind them - the only Transactions link left is the one of the Money menu
		expect(screen.queryByRole("link", { name: "Portfolio" })).not.toBeInTheDocument();
		expect(screen.getByRole("link", { name: "Transactions" })).toHaveAttribute("href", "/transactions");
	});

	it("highlights the investments dashboard on the Investments tab only", () => {
		const { unmount } = renderSidebar("/overview?tab=investments");
		expect(investmentLinks()[0]).toHaveClass("bg-blue-600");
		unmount();

		renderSidebar("/overview?tab=liabilities");
		expect(investmentLinks()[0]).not.toHaveClass("bg-blue-600");
	});

	it("every investments link opens a page - the removed ones did not", () => {
		api.get.mockResolvedValue({ data: [] });
		localStorage.setItem("token", "test-token");
		const notFound = (path: string) => {
			window.history.pushState({}, "", path);
			const { unmount } = render(<App />);
			const missing = !!screen.queryByRole("heading", { name: "Page Not Found" });
			unmount();
			return missing;
		};

		expect(["/investment-accounts", "/investments", "/investment-holdings", "/overview"].map(notFound)).toEqual([false, false, false, false]);
		expect(["/investment-transactions", "/portfolio", "/investments/dashboard"].map(notFound)).toEqual([true, true, true]);
	});
});
