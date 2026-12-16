import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import KitPage from "./Kit";
import { ThemeProvider } from "../../theme";

describe("Kit page (/__kit)", () => {
	beforeEach(() => localStorage.clear());

	it("renders every section and re-themes the app", () => {
		render(
			<ThemeProvider>
				<KitPage />
			</ThemeProvider>,
		);
		expect(screen.getByRole("heading", { level: 1, name: "Every component, every palette" })).toBeInTheDocument();
		[
			"Colour tokens",
			"Typography",
			"Buttons",
			"Status, money and progress",
			"Cards and states",
			"Forms",
			"Dialogs, sheets and menus",
			"Tables, lists and filters",
			"Option D pieces",
		].forEach((title) => expect(screen.getByRole("heading", { level: 2, name: title })).toBeInTheDocument());

		userEvent.click(screen.getByRole("radio", { name: /Royal Indigo/ }));
		expect(document.documentElement.dataset.palette).toBe("indigo");

		userEvent.click(screen.getByRole("radio", { name: /Dark/ }));
		expect(document.documentElement).toHaveClass("dark");
	});

	it("opens the demo dialog from a quick action", async () => {
		render(
			<ThemeProvider>
				<KitPage />
			</ThemeProvider>,
		);
		userEvent.click(screen.getByRole("button", { name: "Expense" }));
		expect(await screen.findByRole("dialog", { name: "Add transaction" })).toBeInTheDocument();
	});
});
