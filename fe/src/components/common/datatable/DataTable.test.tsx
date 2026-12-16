import { fireEvent, render, screen } from "@testing-library/react";
import DataTable from "./DataTable";

const columns = [
	{ key: "name", title: "Name", sortable: true },
	{ key: "code", title: "Code" },
];

const rows = [
	{ id: 1, name: "Parag Parikh", code: "122639" },
	{ id: 2, name: "Infosys", code: "INFY" },
];

describe("DataTable", () => {
	it("counts transactions by default", () => {
		render(
			<DataTable
				mode='client'
				data={rows}
				columns={columns}
			/>,
		);
		expect(screen.getByText(/transactions/)).toBeInTheDocument();
	});

	it("shows the page of the server with its own label and sort", () => {
		const onSort = jest.fn();
		const onPageChange = jest.fn();
		render(
			<DataTable
				mode='server'
				data={rows}
				columns={columns}
				page={1}
				totalPages={3}
				totalRecords={45}
				pageSize={20}
				onPageChange={onPageChange}
				setPageSize={jest.fn()}
				sortBy='name'
				sortOrder='desc'
				onSort={onSort}
				recordLabel='investments'
			/>,
		);

		expect(screen.getByText(/investments/)).toBeInTheDocument();
		expect(screen.getByText("45")).toBeInTheDocument();
		expect(screen.getByText("Name ↓")).toBeInTheDocument();
		fireEvent.click(screen.getByText("Name ↓"));
		expect(onSort).toHaveBeenCalledWith("name");
		fireEvent.click(screen.getByRole("button", { name: "Next" }));
		expect(onPageChange).toHaveBeenCalledWith(2);
	});

	it("says it is loading before saying there is nothing", () => {
		const { rerender } = render(
			<DataTable
				data={[]}
				columns={columns}
				loading
			/>,
		);
		expect(screen.getByText("Loading...")).toBeInTheDocument();

		rerender(
			<DataTable
				data={[]}
				columns={columns}
				emptyText='No investments match the filters'
			/>,
		);
		expect(screen.getByText("No investments match the filters")).toBeInTheDocument();

		rerender(
			<DataTable
				data={[]}
				columns={columns}
			/>,
		);
		expect(screen.getByText("No Records Found")).toBeInTheDocument();
	});
});
