export interface ColumnDef<T> {
	key: string;
	title: string;
	width?: string;
	sortable?: boolean;
	editable?: boolean;
	type?: "text" | "number" | "select";
	options?: any[];
	render?: (row: T) => React.ReactNode;
}

export interface DataTableProps<T> {
	data: T[];
	columns: ColumnDef<T>[];
	loading?: boolean;
	page: number;
	totalPages: number;
	totalRecords: number;
	pageSize: number;
	onPageChange: (page: number) => void;
	sortBy?: string;
	sortOrder?: string;
	onSort?: (field: string) => void;
	searchText?: string;
	onSearch?: (value: string) => void;
	selectable?: boolean;
	selectedIds?: number[];
	onSelectionChange?: (ids: number[]) => void;
	onInlineSave?: (row: any, field: string, value: any) => Promise<void>;
	toolbar?: React.ReactNode;
}
