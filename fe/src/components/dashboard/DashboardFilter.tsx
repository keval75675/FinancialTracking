import { useEffect, Dispatch, SetStateAction } from "react";
import { getDateRange } from "../../utils/helper";

export interface DashboardFilterModel {
	period: string;
	fromDate: string;
	toDate: string;
	accountId: string;
	includeInReports: boolean;
}

interface Props {
	filters: DashboardFilterModel;
	setFilters: Dispatch<SetStateAction<DashboardFilterModel>>;
	accounts: any[];
	onApply: () => void;
	onReset: () => void;
}

export default function DashboardFilter({ filters, setFilters, accounts, onApply, onReset }: Props) {
	useEffect(() => {
		if (filters.period !== "custom") {
			const range = getDateRange(filters.period);

			setFilters((prev) => ({
				...prev,
				fromDate: range.fromDate,
				toDate: range.toDate,
			}));
		}
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [filters.period]);

	return (
		<div className='bg-white rounded-lg border shadow-sm p-4 mb-6'>
			<div className='grid grid-cols-1 md:grid-cols-6 gap-4'>
				<div>
					<label className='block text-sm font-medium mb-1'>Period</label>
					<select
						value={filters.period}
						onChange={(e) =>
							setFilters((prev) => ({
								...prev,
								period: e.target.value,
							}))
						}
						className='w-full border rounded-lg px-3 py-2'
					>
						<option value='currentMonth'>Current Month</option>
						<option value='previousMonth'>Previous Month</option>
						<option value='last3Months'>Last 3 Months</option>
						<option value='last6Months'>Last 6 Months</option>
						<option value='currentFY'>Current Financial Year</option>
						<option value='previousFY'>Previous Financial Year</option>
						<option value='currentYear'>Current Year</option>
						<option value='previousYear'>Previous Year</option>
						<option value='custom'>Custom Range</option>
					</select>
				</div>

				<div>
					<label className='block text-sm font-medium mb-1'>From Date</label>
					<input
						type='date'
						value={filters.fromDate}
						disabled={filters.period !== "custom"}
						onChange={(e) =>
							setFilters((prev) => ({
								...prev,
								fromDate: e.target.value,
							}))
						}
						className='w-full border rounded-lg px-3 py-2 disabled:bg-gray-100'
					/>
				</div>

				<div>
					<label className='block text-sm font-medium mb-1'>To Date</label>
					<input
						type='date'
						value={filters.toDate}
						disabled={filters.period !== "custom"}
						onChange={(e) =>
							setFilters((prev) => ({
								...prev,
								toDate: e.target.value,
							}))
						}
						className='w-full border rounded-lg px-3 py-2 disabled:bg-gray-100'
					/>
				</div>

				<div>
					<label className='block text-sm font-medium mb-1'>Account</label>
					<select
						value={filters.accountId}
						onChange={(e) =>
							setFilters((prev) => ({
								...prev,
								accountId: e.target.value,
							}))
						}
						className='w-full border rounded-lg px-3 py-2'
					>
						<option value=''>All Accounts</option>

						{accounts.map((account) => (
							<option
								key={account.id}
								value={account.id}
							>
								{account.name}
							</option>
						))}
					</select>
				</div>
				<div className='flex items-center gap-2 mt-6'>
					<input
						id='includeInReports'
						type='checkbox'
						checked={filters.includeInReports}
						onChange={(e) =>
							setFilters((prev) => ({
								...prev,
								includeInReports: e.target.checked,
							}))
						}
						className='h-4 w-4 rounded border-gray-300'
					/>

					<label
						htmlFor='includeInReports'
						className='text-sm font-medium cursor-pointer'
					>
						Include Transfer Transactions
					</label>
				</div>
				<div className='flex items-end gap-2'>
					<button
						onClick={onApply}
						className=' bg-blue-600 text-white px-4 py-2 rounded-lg hover:bg-blue-700'
					>
						Apply
					</button>

					<button
						onClick={onReset}
						className=' border px-4 py-2 rounded-lg'
					>
						Reset
					</button>
				</div>
			</div>
		</div>
	);
}
