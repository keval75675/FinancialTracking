import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import API from "../../services/api";
import ProfileSettings from "./ProfileSettings";
import RegionSettings from "./RegionSettings";
import SecuritySettings from "./SecuritySettings";
import SettingsIndex from "./SettingsIndex";
import { readCurrentUser } from "../../app/session";
import { ShellContext } from "../../components/shell";
import { notify } from "../../utils/noty";

jest.mock("../../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

jest.mock("../../utils/noty", () => ({
	notify: { success: jest.fn(), error: jest.fn(), info: jest.fn() },
}));

const mockedApi = API as jest.Mocked<typeof API>;

const me = {
	id: 7,
	email: "asha@example.com",
	first_name: "Asha",
	last_name: "Rao",
	mobile: "9876543210",
	currency: "INR",
	financial_year_start_month: 4,
	role: { code: "USER", name: "User" },
	permissions: [],
};

const renderAt = (path: string, isDesktop = true) =>
	render(
		<MemoryRouter initialEntries={[path]}>
			<ShellContext.Provider value={{ openSearch: jest.fn(), openMore: jest.fn(), openAppearance: jest.fn(), isDesktop }}>
				<Routes>
					<Route
						path='/settings'
						element={<SettingsIndex />}
					/>
					<Route
						path='/settings/profile'
						element={<ProfileSettings />}
					/>
					<Route
						path='/settings/region'
						element={<RegionSettings />}
					/>
					<Route
						path='/settings/security'
						element={<SecuritySettings />}
					/>
				</Routes>
			</ShellContext.Provider>
		</MemoryRouter>,
	);

beforeEach(() => {
	jest.clearAllMocks();
	localStorage.clear();
	localStorage.setItem("token", "old-token");
	localStorage.setItem("user", JSON.stringify({ first_name: "Asha", email: "asha@example.com", currency: "INR" }));
	mockedApi.get.mockResolvedValue({ data: me });
	mockedApi.put.mockImplementation(async (_url: string, body: any) => ({ data: { ...me, ...body } }));
});

describe("Settings - Profile", () => {
	it("loads the profile from the API; the email is read only", async () => {
		renderAt("/settings/profile");

		await waitFor(() => expect(screen.getByLabelText(/^Last name/)).toHaveValue("Rao"));
		expect(mockedApi.get).toHaveBeenCalledWith("/auth/me");
		expect(screen.getByLabelText(/^First name/)).toHaveValue("Asha");
		expect(screen.getByLabelText(/^Mobile/)).toHaveValue("9876543210");
		expect(screen.getByLabelText(/^Email/)).toBeDisabled();
		// nothing changed yet
		expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
	});

	it("saves the name and mobile and updates the stored user", async () => {
		renderAt("/settings/profile");
		await waitFor(() => expect(screen.getByLabelText(/^Last name/)).toHaveValue("Rao"));

		fireEvent.change(screen.getByLabelText(/^First name/), { target: { value: " Asha K " } });
		fireEvent.change(screen.getByLabelText(/^Mobile/), { target: { value: "" } });
		fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

		await waitFor(() => expect(mockedApi.put).toHaveBeenCalledWith("/auth/me", { first_name: "Asha K", last_name: "Rao", mobile: null }));
		await waitFor(() => expect(notify.success).toHaveBeenCalledWith("Profile saved"));
		expect(readCurrentUser()).toEqual(expect.objectContaining({ first_name: "Asha K", mobile: null, email: "asha@example.com" }));
	});

	it("requires the first name", async () => {
		renderAt("/settings/profile");
		await waitFor(() => expect(screen.getByLabelText(/^Last name/)).toHaveValue("Rao"));

		fireEvent.change(screen.getByLabelText(/^First name/), { target: { value: "  " } });
		fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

		expect(await screen.findByText("First name is required")).toBeInTheDocument();
		expect(mockedApi.put).not.toHaveBeenCalled();
	});

	it("shows the API error", async () => {
		mockedApi.put.mockRejectedValue({ response: { data: { detail: "You may not change your profile." } } });
		renderAt("/settings/profile");
		await waitFor(() => expect(screen.getByLabelText(/^Last name/)).toHaveValue("Rao"));

		fireEvent.change(screen.getByLabelText(/^Last name/), { target: { value: "R" } });
		fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

		await waitFor(() => expect(notify.error).toHaveBeenCalledWith("You may not change your profile."));
	});
});

describe("Settings - Region & currency", () => {
	it("previews and saves the currency and the financial year start", async () => {
		renderAt("/settings/region");
		await waitFor(() => expect(mockedApi.get).toHaveBeenCalledWith("/auth/me"));

		fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "USD" } });
		fireEvent.change(screen.getByLabelText("Financial year starts in"), { target: { value: "1" } });
		expect(screen.getByTestId("region-preview")).toHaveTextContent("$12,34,567.50");
		expect(screen.getByTestId("region-preview")).toHaveTextContent(/Jan \d{4} – Dec \d{4}/);

		fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

		await waitFor(() => expect(mockedApi.put).toHaveBeenCalledWith("/auth/me", { currency: "USD", financial_year_start_month: 1 }));
		await waitFor(() => expect(readCurrentUser()).toEqual(expect.objectContaining({ currency: "USD", financial_year_start_month: 1 })));
	});
});

describe("Settings - Security", () => {
	const fill = (current: string, next: string, confirm: string) => {
		fireEvent.change(screen.getByLabelText(/^Current password/), { target: { value: current } });
		fireEvent.change(screen.getByLabelText(/^New password/), { target: { value: next } });
		fireEvent.change(screen.getByLabelText(/^Confirm new password/), { target: { value: confirm } });
		fireEvent.click(screen.getByRole("button", { name: "Change password" }));
	};

	it("checks the new password before sending it", async () => {
		renderAt("/settings/security");

		fill("", "short", "other");

		expect(await screen.findByText("Enter your current password")).toBeInTheDocument();
		expect(screen.getByText("The new password does not meet the rules below.")).toBeInTheDocument();
		expect(screen.getByText("The passwords do not match.")).toBeInTheDocument();
		expect(within(screen.getByRole("list", { name: "Password rules" })).getAllByRole("listitem")[0]).toHaveAttribute("data-met", "false");
		expect(mockedApi.post).not.toHaveBeenCalled();
	});

	it("changes the password and keeps the session with the new tokens", async () => {
		mockedApi.post.mockResolvedValue({ data: { access_token: "new-token", refresh_token: "new-refresh", user: me } });
		renderAt("/settings/security");

		fill("oldpass123", "newpass456", "newpass456");

		await waitFor(() =>
			expect(mockedApi.post).toHaveBeenCalledWith("/auth/change-password", { current_password: "oldpass123", new_password: "newpass456" }),
		);
		await waitFor(() => expect(localStorage.getItem("token")).toBe("new-token"));
		expect(localStorage.getItem("refresh_token")).toBe("new-refresh");
		expect(notify.success).toHaveBeenCalledWith("Password changed - other devices were signed out");
		expect(screen.getByLabelText(/^Current password/)).toHaveValue("");
	});

	it("shows why the password was not changed", async () => {
		mockedApi.post.mockRejectedValue({ response: { data: { detail: "The current password is wrong." } } });
		renderAt("/settings/security");

		fill("wrong-pass1", "newpass456", "newpass456");

		expect(await screen.findByRole("alert")).toHaveTextContent("The current password is wrong.");
		expect(localStorage.getItem("token")).toBe("old-token");
	});
});

describe("Settings - index", () => {
	it("opens the profile on desktop", async () => {
		renderAt("/settings");
		expect(await screen.findByRole("link", { name: "Profile" })).toHaveAttribute("aria-current", "page");
	});

	it("lists the settings on phones", () => {
		renderAt("/settings", false);
		const menu = screen.getByRole("navigation", { name: "Settings" });
		expect(within(menu).getByRole("link", { name: /Security/ })).toHaveAttribute("href", "/settings/security");
		expect(screen.getByRole("button", { name: "Log out" })).toBeInTheDocument();
	});
});
