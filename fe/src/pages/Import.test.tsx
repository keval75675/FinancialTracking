import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import API from "../services/api";
import Import from "./Import";
import { mockBankAccounts, mockCategories, mockSubCategories, mockTypes } from "../test-utils/transactionFixtures";

jest.mock("../services/api", () => ({
	__esModule: true,
	default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
}));

jest.mock("../services/liabilityService", () => ({
	liabilityService: { getImportMatches: () => Promise.resolve([]) },
}));

const mockedApi = API as jest.Mocked<typeof API>;
const master: Record<string, any[]> = {
	"/master/types": mockTypes,
	"/master/categories": mockCategories,
	"/master/subcategories": mockSubCategories,
	"/master/accounts": mockBankAccounts,
};

const rows = [
	{ txn_date: "01/03/2025", description: "AMAZON PAY", amount: -2500, type_id: 1, category_id: null, subcategory_id: null },
	{ txn_date: "02/03/2025", description: "SALARY", amount: 50000, type_id: 2, category_id: 3, subcategory_id: null },
];

const renderPage = () =>
	render(
		<MemoryRouter>
			<Import />
		</MemoryRouter>,
	);

const file = () => new File(["date,description"], "statement.csv", { type: "text/csv" });

beforeEach(() => {
	jest.clearAllMocks();
	mockedApi.get.mockImplementation(async (url: string) => ({ data: master[url] || [] }));
});

describe("Import page", () => {
	it("explains the file format before anything is uploaded", () => {
		renderPage();
		expect(screen.getByRole("heading", { name: "Import transactions", level: 1 })).toBeInTheDocument();
		expect(screen.getByText("Required Columns")).toBeInTheDocument();
		expect(screen.getByText("Dates as DD/MM/YYYY")).toBeInTheDocument();
		expect(screen.queryByText("Preview Transactions")).not.toBeInTheDocument();
	});

	it("uploads the chosen file and shows the rows with their totals", async () => {
		mockedApi.post.mockResolvedValue({ data: rows });
		renderPage();

		fireEvent.change(screen.getByLabelText("Statement file"), { target: { files: [file()] } });

		expect(await screen.findByText("Preview Transactions")).toBeInTheDocument();
		const [url, body] = mockedApi.post.mock.calls[0] as [string, FormData];
		expect(url).toBe("/transactions/upload");
		expect((body.get("file") as File).name).toBe("statement.csv");
		expect(screen.getByText("statement.csv")).toBeInTheDocument();
		expect(screen.getAllByLabelText("Description")).toHaveLength(2);
		expect(screen.getByText("₹50,000")).toBeInTheDocument();
		expect(screen.getByText("\u2212₹2,500")).toBeInTheDocument();
	});

	it("accepts a dropped file", async () => {
		mockedApi.post.mockResolvedValue({ data: rows });
		renderPage();

		fireEvent.drop(screen.getByTestId("drop-zone"), { dataTransfer: { files: [file()] } });

		await waitFor(() => expect(mockedApi.post).toHaveBeenCalledWith("/transactions/upload", expect.any(FormData)));
		expect(await screen.findByText("Preview Transactions")).toBeInTheDocument();
	});

	it("says why a file could not be read", async () => {
		jest.spyOn(console, "error").mockImplementation(() => {});
		mockedApi.post.mockRejectedValue({ response: { data: { detail: "Unsupported file format" } } });
		renderPage();

		fireEvent.change(screen.getByLabelText("Statement file"), { target: { files: [file()] } });

		expect(await screen.findByRole("alert")).toHaveTextContent("Unsupported file format");
		expect(screen.queryByText("Preview Transactions")).not.toBeInTheDocument();
	});
});
