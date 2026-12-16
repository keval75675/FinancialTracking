import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import API from "../services/api";
import Login from "./Login";
import Register from "./Register";
import { checkPassword, isPasswordValid } from "../lib/password";

jest.mock("../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

jest.mock("../utils/noty", () => ({
	notify: { success: jest.fn(), error: jest.fn(), info: jest.fn() },
}));

const mockedApi = API as jest.Mocked<typeof API>;
const { notify } = jest.requireMock("../utils/noty");
const realLocation = window.location;

const renderAuth = (path = "/login", state?: unknown) =>
	render(
		<MemoryRouter initialEntries={[{ pathname: path, state }]}>
			<Routes>
				<Route
					path='/login'
					element={<Login />}
				/>
				<Route
					path='/register'
					element={<Register />}
				/>
			</Routes>
		</MemoryRouter>,
	);

beforeEach(() => {
	jest.clearAllMocks();
	localStorage.clear();
	// the login sends the browser to the app with a full page load
	delete (window as any).location;
	(window as any).location = { href: "/login" };
});

afterAll(() => {
	(window as any).location = realLocation;
});

describe("Login", () => {
	it("shows the sign in form with a link to sign up", () => {
		renderAuth();
		expect(screen.getByRole("heading", { name: "Welcome back", level: 1 })).toBeInTheDocument();
		expect(screen.getAllByText("Finance Tracker").length).toBeGreaterThan(0);
		expect(screen.getByRole("link", { name: "Create an account" })).toHaveAttribute("href", "/register");
		expect(document.title).toBe("Sign in · Finance Tracker");
		// no dead links: there is no password reset yet
		expect(screen.queryByText(/Forgot/)).not.toBeInTheDocument();
	});

	it("checks the fields before calling the API", () => {
		renderAuth();
		fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
		expect(screen.getByText("Enter your email address.")).toBeInTheDocument();
		expect(screen.getByText("Enter your password.")).toBeInTheDocument();
		expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");

		fireEvent.change(screen.getByLabelText("Email"), { target: { value: "keval" } });
		fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
		expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument();
		expect(mockedApi.post).not.toHaveBeenCalled();
	});

	it("signs in with Enter, keeps the session and opens the app", async () => {
		mockedApi.post.mockResolvedValue({ data: { access_token: "a", refresh_token: "r", user: { first_name: "Keval" } } });
		renderAuth();

		fireEvent.change(screen.getByLabelText("Email"), { target: { value: " keval@example.com " } });
		fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret123" } });
		fireEvent.submit(screen.getByLabelText("Password").closest("form") as HTMLFormElement);

		await waitFor(() => expect(window.location.href).toBe("/"));
		expect(mockedApi.post).toHaveBeenCalledWith("/auth/login", { email: "keval@example.com", password: "secret123" });
		expect(localStorage.getItem("token")).toBe("a");
		expect(localStorage.getItem("refresh_token")).toBe("r");
		expect(JSON.parse(localStorage.getItem("user") || "{}").first_name).toBe("Keval");
	});

	it("goes back to the page that needed the login", async () => {
		mockedApi.post.mockResolvedValue({ data: { access_token: "a", refresh_token: "r", user: {} } });
		renderAuth("/login", { from: { pathname: "/budgets", search: "?status=ACTIVE" } });

		fireEvent.change(screen.getByLabelText("Email"), { target: { value: "keval@example.com" } });
		fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret123" } });
		fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

		await waitFor(() => expect(window.location.href).toBe("/budgets?status=ACTIVE"));
	});

	it("shows the server message when the login fails", async () => {
		mockedApi.post.mockRejectedValue({ response: { data: { detail: "Invalid email or password" } } });
		renderAuth();

		fireEvent.change(screen.getByLabelText("Email"), { target: { value: "keval@example.com" } });
		fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong" } });
		fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

		expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password");
		expect(localStorage.getItem("token")).toBeNull();
		expect(window.location.href).toBe("/login");
	});

	it("shows and hides the password", () => {
		renderAuth();
		const input = screen.getByLabelText("Password");
		expect(input).toHaveAttribute("type", "password");
		fireEvent.click(screen.getByRole("button", { name: "Show password" }));
		expect(input).toHaveAttribute("type", "text");
		fireEvent.click(screen.getByRole("button", { name: "Hide password" }));
		expect(input).toHaveAttribute("type", "password");
	});
});

describe("Register", () => {
	// required fields have a "*" after the label
	const field = (label: string) => screen.getByLabelText(new RegExp(`^${label}\\*?$`));
	const fill = (values: Record<string, string>) =>
		Object.entries(values).forEach(([label, value]) => fireEvent.change(field(label), { target: { value } }));

	it("shows which password rules are met", () => {
		renderAuth("/register");
		expect(screen.getByRole("heading", { name: "Create your account", level: 1 })).toBeInTheDocument();

		fill({ Password: "abc" });
		const rules = Array.from(screen.getByRole("list", { name: "Password rules" }).querySelectorAll("li"));
		expect(rules.map((x) => [x.textContent?.replace(/\((done|missing)\)/, "").trim(), x.dataset.met])).toEqual([
			["8 or more characters", "false"],
			["A letter", "true"],
			["A number", "false"],
			["No spaces at the ends", "true"],
		]);
	});

	it("checks the form before calling the API", () => {
		renderAuth("/register");
		fill({ Email: "keval@example.com", Password: "abcdefgh1", "Confirm password": "abcdefgh2" });
		fireEvent.click(screen.getByRole("button", { name: "Create account" }));

		expect(screen.getByText("Enter your first name.")).toBeInTheDocument();
		expect(screen.getByText("Passwords do not match.")).toBeInTheDocument();
		expect(mockedApi.post).not.toHaveBeenCalled();
	});

	it("creates the account and opens the sign in with the email filled in", async () => {
		mockedApi.post.mockResolvedValue({ data: { message: "User created" } });
		renderAuth("/register");

		fill({
			"First name": "Keval",
			"Last name": "Patel",
			Mobile: "9876543210",
			Email: "keval@example.com",
			Password: "abcdefgh1",
			"Confirm password": "abcdefgh1",
		});
		fireEvent.click(screen.getByRole("button", { name: "Create account" }));

		expect(await screen.findByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
		expect(mockedApi.post).toHaveBeenCalledWith("/auth/register", {
			first_name: "Keval",
			last_name: "Patel",
			mobile: "9876543210",
			email: "keval@example.com",
			password: "abcdefgh1",
		});
		expect(notify.success).toHaveBeenCalledWith("Account created - sign in to continue");
		expect(screen.getByLabelText("Email")).toHaveValue("keval@example.com"); // the sign in form
	});

	it("shows why the server refused", async () => {
		mockedApi.post.mockRejectedValue({ response: { status: 403, data: { detail: "Sign up is closed. Ask an administrator for an account." } } });
		renderAuth("/register");

		fill({ "First name": "Keval", Email: "keval@example.com", Password: "abcdefgh1", "Confirm password": "abcdefgh1" });
		fireEvent.click(screen.getByRole("button", { name: "Create account" }));

		expect(await screen.findByRole("alert")).toHaveTextContent("Sign up is closed");
	});
});

describe("password rules", () => {
	it("match the API policy", () => {
		expect(isPasswordValid("abcdefg1")).toBe(true);
		expect(isPasswordValid("abcdefgh")).toBe(false); // no digit
		expect(isPasswordValid("12345678")).toBe(false); // no letter
		expect(isPasswordValid("abcdef1")).toBe(false); // too short
		expect(isPasswordValid(" abcdefg1")).toBe(false); // leading space
		expect(isPasswordValid(`a1${"x".repeat(127)}`)).toBe(false); // too long
		expect(checkPassword("").every((rule) => !rule.ok || rule.key === "letter")).toBe(true);
	});
});
