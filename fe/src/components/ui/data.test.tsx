import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DataTable, DataTableColumn } from "./DataTable";
import { ResponsiveList } from "./ResponsiveList";
import { Pagination, pageItems } from "./Pagination";
import { FilterBar } from "./FilterBar";
import { FilterChip } from "./FilterChip";
import { SearchInput } from "./SearchInput";
import { SelectionBar } from "./SelectionBar";

interface Txn {
	id: number;
	date: string;
	name: string;
	amount: number;
}

const rows: Txn[] = [
	{ id: 1, date: "2025-11-21", name: "Swiggy", amount: -640 },
	{ id: 2, date: "2025-11-21", name: "Salary", amount: 185000 },
	{ id: 3, date: "2025-11-20", name: "Rent", amount: -28500 },
];

const columns: DataTableColumn<Txn>[] = [
	{ key: "date", header: "Date", sortable: true },
	{ key: "name", header: "Description" },
	{ key: "amount", header: "Amount", align: "right", sortable: true, cell: (r) => `₹${r.amount}` },
];

const mockPhone = (phone: boolean) => {
	(window as any).matchMedia = jest
		.fn()
		.mockImplementation(() => ({ matches: !phone, addEventListener: jest.fn(), removeEventListener: jest.fn() }));
};

afterEach(() => {
	delete (window as any).matchMedia;
});

describe("DataTable", () => {
	it("renders rows, sorting state and sort clicks", () => {
		const onSort = jest.fn();
		render(
			<DataTable
				caption='Transactions'
				columns={columns}
				rows={rows}
				sort={{ by: "date", order: "desc" }}
				onSort={onSort}
			/>,
		);
		const table = screen.getByRole("table", { name: "Transactions" });
		expect(within(table).getAllByRole("row")).toHaveLength(4);
		expect(screen.getByRole("columnheader", { name: /Date/ })).toHaveAttribute("aria-sort", "descending");
		userEvent.click(screen.getByRole("button", { name: /Amount/ }));
		expect(onSort).toHaveBeenCalledWith("amount");
		expect(screen.getByText("₹185000")).toBeInTheDocument();
	});

	it("selects rows and all rows", () => {
		const onChange = jest.fn();
		const { rerender } = render(
			<DataTable
				columns={columns}
				rows={rows}
				selection={{ selected: [], onChange, rowLabel: (r: Txn) => `Select ${r.name}` }}
			/>,
		);
		userEvent.click(screen.getByRole("checkbox", { name: "Select Rent" }));
		expect(onChange).toHaveBeenLastCalledWith([3]);
		userEvent.click(screen.getByRole("checkbox", { name: "Select all rows" }));
		expect(onChange).toHaveBeenLastCalledWith([1, 2, 3]);

		rerender(
			<DataTable
				columns={columns}
				rows={rows}
				selection={{ selected: [1], onChange }}
			/>,
		);
		expect(screen.getByRole("checkbox", { name: "Select all rows" })).toHaveAttribute("data-state", "indeterminate");
		expect(screen.getAllByRole("row")[1]).toHaveAttribute("data-state", "selected");
	});

	it("shows loading and empty states", () => {
		const { rerender } = render(
			<DataTable
				columns={columns}
				rows={[]}
				loading
			/>,
		);
		expect(screen.getByText("Loading...")).toBeInTheDocument();
		rerender(
			<DataTable
				columns={columns}
				rows={[]}
				empty={<p>No transactions yet</p>}
			/>,
		);
		expect(screen.getByText("No transactions yet")).toBeInTheDocument();
	});
});

describe("ResponsiveList", () => {
	it("is a table on wide screens", () => {
		render(
			<ResponsiveList
				columns={columns}
				rows={rows}
				renderCard={(r) => <div>card {r.name}</div>}
			/>,
		);
		expect(screen.getByRole("table")).toBeInTheDocument();
		expect(screen.queryByText("card Swiggy")).not.toBeInTheDocument();
	});

	it("is a grouped card list on phones", () => {
		mockPhone(true);
		const onRowClick = jest.fn();
		render(
			<ResponsiveList
				columns={columns}
				rows={rows}
				groupBy={(r) => r.date}
				renderGroupHeader={(key, items) => (
					<span>
						{key} ({items.length})
					</span>
				)}
				renderCard={(r) => <div>card {r.name}</div>}
				onRowClick={onRowClick}
			/>,
		);
		expect(screen.queryByRole("table")).not.toBeInTheDocument();
		expect(screen.getByText("2025-11-21 (2)")).toBeInTheDocument();
		expect(screen.getByText("2025-11-20 (1)")).toBeInTheDocument();
		userEvent.click(screen.getByText("card Rent"));
		expect(onRowClick).toHaveBeenCalledWith(rows[2]);
	});
});

describe("Pagination", () => {
	it("builds page items with gaps", () => {
		expect(pageItems(1, 5)).toEqual([1, 2, 3, 4, 5]);
		expect(pageItems(6, 13)).toEqual([1, "gap", 5, 6, 7, "gap", 13]);
		expect(pageItems(1, 13)).toEqual([1, 2, "gap", 13]);
	});

	it("shows the range, changes page and page size", () => {
		const onPageChange = jest.fn();
		const onPageSizeChange = jest.fn();
		render(
			<Pagination
				page={1}
				totalPages={13}
				totalRecords={248}
				pageSize={20}
				onPageChange={onPageChange}
				onPageSizeChange={onPageSizeChange}
				recordLabel='transactions'
			/>,
		);
		expect(screen.getByText("248")).toBeInTheDocument();
		expect(screen.getByText(/transactions/)).toBeInTheDocument();
		expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
		expect(screen.getByRole("button", { name: "1" })).toHaveAttribute("aria-current", "page");
		userEvent.click(screen.getByRole("button", { name: "Next" }));
		expect(onPageChange).toHaveBeenCalledWith(2);
		userEvent.selectOptions(screen.getByRole("combobox", { name: "Rows per page" }), "50");
		expect(onPageSizeChange).toHaveBeenCalledWith(50);
	});
});

describe("FilterBar / FilterChip / SearchInput / SelectionBar", () => {
	it("shows chips inline on wide screens and clears them", () => {
		const onClearAll = jest.fn();
		const onClearAccount = jest.fn();
		render(
			<FilterBar
				chips={
					<>
						<FilterChip
							label='Account'
							value='HDFC Savings'
							onClear={onClearAccount}
						/>
						<FilterChip label='Category' />
					</>
				}
				activeCount={1}
				onClearAll={onClearAll}
			/>,
		);
		expect(screen.getByRole("button", { name: "Filter by Category" })).toBeInTheDocument();
		userEvent.click(screen.getByRole("button", { name: "Clear Account filter" }));
		expect(onClearAccount).toHaveBeenCalled();
		userEvent.click(screen.getByRole("button", { name: "Clear all" }));
		expect(onClearAll).toHaveBeenCalled();
	});

	it("moves the filters into a sheet on phones", async () => {
		mockPhone(true);
		render(
			<FilterBar
				chips={<span>chips</span>}
				sheet={<label>Only uncategorised</label>}
				activeCount={2}
			/>,
		);
		expect(screen.queryByText("chips")).not.toBeInTheDocument();
		userEvent.click(screen.getByRole("button", { name: "Filters, 2 active" }));
		expect(await screen.findByRole("dialog", { name: "Filters" })).toHaveTextContent("Only uncategorised");
	});

	it("debounces the search and clears it", () => {
		jest.useFakeTimers();
		const onValueChange = jest.fn();
		render(
			<SearchInput
				value=''
				onValueChange={onValueChange}
				debounceMs={300}
				placeholder='Search transactions'
			/>,
		);
		fireEvent.change(screen.getByRole("searchbox", { name: "Search transactions" }), { target: { value: "swig" } });
		expect(onValueChange).not.toHaveBeenCalled();
		act(() => {
			jest.advanceTimersByTime(300);
		});
		expect(onValueChange).toHaveBeenCalledWith("swig");
		jest.useRealTimers();
	});

	it("shows the selection bar only with a selection", () => {
		const onClear = jest.fn();
		const onDelete = jest.fn();
		const { rerender } = render(
			<SelectionBar
				count={0}
				onClear={onClear}
			>
				<SelectionBar.Action onClick={onDelete}>Delete</SelectionBar.Action>
			</SelectionBar>,
		);
		expect(screen.queryByRole("region")).not.toBeInTheDocument();
		rerender(
			<SelectionBar
				count={2}
				onClear={onClear}
			>
				<SelectionBar.Action
					onClick={onDelete}
					danger
				>
					Delete
				</SelectionBar.Action>
			</SelectionBar>,
		);
		expect(screen.getByRole("region", { name: "Selection actions" })).toHaveTextContent("2 selected");
		userEvent.click(screen.getByRole("button", { name: "Delete" }));
		userEvent.click(screen.getByRole("button", { name: "Clear selection" }));
		expect(onDelete).toHaveBeenCalled();
		expect(onClear).toHaveBeenCalled();
	});
});
