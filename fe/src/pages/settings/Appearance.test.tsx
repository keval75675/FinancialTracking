import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import AppearanceSettings from "./AppearanceSettings";
import { ThemeProvider } from "../../theme";
import { readThemePrefs } from "../../theme/themePrefs";
import { ShellContext } from "../../components/shell";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

const html = document.documentElement;

const renderPage = (isDesktop = true) =>
	render(
		<MemoryRouter initialEntries={["/settings/appearance"]}>
			<ThemeProvider>
				<ShellContext.Provider value={{ openSearch: jest.fn(), openMore: jest.fn(), openAppearance: jest.fn(), isDesktop }}>
					<AppearanceSettings />
				</ShellContext.Provider>
			</ThemeProvider>
		</MemoryRouter>,
	);

beforeEach(() => {
	localStorage.clear();
	html.className = "";
	delete (window as any).matchMedia;
});

describe("Settings - Appearance", () => {
	it("shows the settings menu beside the mode, palette and display cards on desktop", () => {
		renderPage();

		expect(screen.getByRole("heading", { name: "Settings", level: 1 })).toBeInTheDocument();
		const menu = screen.getByRole("navigation", { name: "Settings" });
		expect(within(menu).getByRole("link", { name: "Appearance" })).toHaveAttribute("aria-current", "page");
		expect(within(menu).getByRole("link", { name: "Categories" })).toHaveAttribute("href", "/settings/categories");
		expect(screen.getByRole("region", { name: "Mode" })).toBeInTheDocument();
		expect(screen.getByRole("region", { name: "Colour palette" })).toBeInTheDocument();
		expect(screen.getByRole("region", { name: "Display" })).toBeInTheDocument();
	});

	it("switches mode and palette at once and keeps them after a reload", () => {
		renderPage();

		fireEvent.click(screen.getByRole("radio", { name: /Dark/ }));
		expect(html).toHaveClass("dark");

		const palettes = screen.getByRole("radiogroup", { name: "Colour palette" });
		fireEvent.click(within(palettes).getByRole("radio", { name: /Royal Indigo/ }));
		expect(html.dataset.palette).toBe("indigo");
		expect(within(palettes).getByRole("radio", { name: /Royal Indigo/ })).toHaveAttribute("aria-checked", "true");

		expect(readThemePrefs()).toEqual(expect.objectContaining({ mode: "dark", palette: "indigo" }));
	});

	it("changes density, number format, hide amounts and reduce motion", () => {
		renderPage();

		fireEvent.click(within(screen.getByRole("radiogroup", { name: "Density" })).getByRole("radio", { name: "Compact" }));
		expect(html.dataset.density).toBe("compact");

		fireEvent.click(within(screen.getByRole("radiogroup", { name: "Number format" })).getByRole("radio", { name: "₹1.25 M" }));
		fireEvent.click(screen.getByRole("switch", { name: /Hide amounts/ }));
		fireEvent.click(screen.getByRole("switch", { name: /Reduce motion/ }));

		expect(html.dataset.hideAmounts).toBe("true");
		expect(html.dataset.motion).toBe("reduced");
		expect(readThemePrefs()).toEqual(
			expect.objectContaining({ density: "compact", numberFormat: "international", hideAmounts: true, reduceMotion: true }),
		);
	});

	it("has a back button to the settings list on phones", () => {
		renderPage(false);

		expect(screen.getByRole("heading", { name: "Appearance", level: 1 })).toBeInTheDocument();
		expect(screen.getByRole("button", { name: "Back to settings" })).toBeInTheDocument();
		expect(screen.queryByRole("navigation", { name: "Settings" })).not.toBeInTheDocument();
	});
});
