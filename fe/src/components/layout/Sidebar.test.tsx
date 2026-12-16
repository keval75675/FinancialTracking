import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";
import Navbar from "./Navbar";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

describe("Layout - recurring transactions navigation", () => {
	it("links to the recurring transactions page from the Money menu", () => {
		render(
			<MemoryRouter initialEntries={["/recurring-transactions"]}>
				<Sidebar />
			</MemoryRouter>,
		);

		const link = screen.getByRole("link", { name: "Recurring" });
		expect(link).toHaveAttribute("href", "/recurring-transactions");
		// active route is highlighted
		expect(link).toHaveClass("bg-blue-600");
	});

	it("shows the page title in the navbar", () => {
		render(
			<MemoryRouter initialEntries={["/recurring-transactions"]}>
				<Navbar />
			</MemoryRouter>,
		);
		expect(screen.getByRole("heading", { name: "Recurring Transactions" })).toBeInTheDocument();
	});
});
