interface Props {
	page: number;
	totalPages: number;
	totalRecords: number;
	pageSize: number;
	onPageChange: (page: number) => void;
	setPageSize: (size: number) => void;
	/** what is counted - "of 120 transactions" */
	recordLabel?: string;
}

export default function DataTablePagination({ page, totalPages, totalRecords, pageSize, onPageChange, setPageSize, recordLabel = "transactions" }: Props) {
	const startRecord = totalRecords === 0 ? 0 : (page - 1) * pageSize + 1;
	const endRecord = Math.min(page * pageSize, totalRecords);

	const generatePages = () => {
		const pages: (number | string)[] = [];
		if (totalPages <= 7) {
			for (let i = 1; i <= totalPages; i++) {
				pages.push(i);
			}
			return pages;
		}

		pages.push(1);
		if (page > 3) {
			pages.push("...");
		}

		const start = Math.max(2, page - 1);
		const end = Math.min(totalPages - 1, page + 1);
		for (let i = start; i <= end; i++) {
			pages.push(i);
		}

		if (page < totalPages - 2) {
			pages.push("...");
		}
		pages.push(totalPages);
		return pages;
	};

	return (
		<div className=' flex flex-col md:flex-row justify-between items-center gap-4 mt-4 px-4 py-3 bg-white'>
			<div className='text-sm text-gray-600'>
				<select
					value={pageSize}
					onChange={(e) => {
						onPageChange(1);
						setPageSize(Number(e.target.value));
					}}
					className='border rounded-lg px-2 py-1 mr-2'
				>
					<option value={10}>10</option>
					<option value={20}>20</option>
					<option value={50}>50</option>
					<option value={100}>100</option>
				</select>
				Showing
				<span className='font-semibold mx-1'>{startRecord}</span>-<span className='font-semibold mx-1'>{endRecord}</span>
				of
				<span className='font-semibold mx-1'>{totalRecords}</span>
				{recordLabel}
			</div>

			<div className='flex items-center gap-2'>
				<button
					disabled={page === 1}
					onClick={() => onPageChange(page - 1)}
					className=' px-3 py-1 border rounded-lg disabled:opacity-50'
				>
					Previous
				</button>

				{generatePages().map((item, index) => {
					if (item === "...") {
						return (
							<span
								key={index}
								className='px-2'
							>
								...
							</span>
						);
					}

					return (
						<button
							key={item}
							onClick={() => onPageChange(Number(item))}
							className={` px-3 py-1 rounded-lg border ${page === item ? "bg-blue-600 text-white" : "bg-white"}`}
						>
							{item}
						</button>
					);
				})}

				<button
					disabled={page === totalPages}
					onClick={() => onPageChange(page + 1)}
					className=' px-3 py-1 border rounded-lg disabled:opacity-50'
				>
					Next
				</button>
			</div>
		</div>
	);
}
