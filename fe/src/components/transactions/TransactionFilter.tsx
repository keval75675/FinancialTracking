import { Search, RotateCcw } from "lucide-react";

interface Props {
	search: string;
	setSearch: (value: string) => void;
	startDate: string;
	setStartDate: (value: string) => void;
	endDate: string;
	setEndDate: (value: string) => void;
	typeId: string;
	setTypeId: (value: string) => void;
	categoryId: string;
	setCategoryId: (value: string) => void;
	subCategoryId: string;
	setSubCategoryId: (value: string) => void;
	accountId: string;
	setAccountId: (value: string) => void;
	types: any[];
	categories: any[];
	subCategories: any[];
	accounts: any[];
	onReset: () => void;
	onApply: () => void;
}

export default function TransactionFilters({
	search,
	setSearch,
	startDate,
	setStartDate,
	endDate,
	setEndDate,
	typeId,
	setTypeId,
	categoryId,
	setCategoryId,
	subCategoryId,
	setSubCategoryId,
	accountId,
	setAccountId,
	types,
	categories,
	subCategories,
	accounts,
	onReset,
	onApply,
}: Props) {
	return (
		<div className='bg-white rounded-2xl shadow p-4 mb-6'>
			<div className='grid grid-cols-1 md:grid-cols-4 xl:grid-cols-8 gap-4'>
				{/* SEARCH */}
				<div className='relative'>
					<Search
						className='absolute left-3 top-3 text-gray-400'
						size={18}
					/>

					<input
						type='text'
						placeholder='Search...'
						value={search}
						onChange={(e) => setSearch(e.target.value)}
						className='w-full border rounded-xl pl-10 pr-4 py-2'
					/>
				</div>

				{/* FROM DATE */}
				<input
					type='date'
					value={startDate}
					onChange={(e) => setStartDate(e.target.value)}
					className='border rounded-xl px-3 py-2'
				/>

				{/* TO DATE */}
				<input
					type='date'
					value={endDate}
					onChange={(e) => setEndDate(e.target.value)}
					className='border rounded-xl px-3 py-2'
				/>

				{/* TYPE */}
				<select
					value={typeId}
					onChange={(e) => setTypeId(e.target.value)}
					className='border rounded-xl px-3 py-2'
				>
					<option value=''>All Types</option>

					{types.map((type: any) => (
						<option
							key={type.id}
							value={type.id}
						>
							{type.name}
						</option>
					))}
				</select>

				{/* CATEGORY */}
				<select
					value={categoryId}
					onChange={(e) => {
						setCategoryId(e.target.value);
					}}
					className='border rounded-xl px-3 py-2'
				>
					<option value=''>All Categories</option>

					{categories.map((cat) => (
						<option
							key={cat.id}
							value={cat.id}
						>
							{cat.name}
						</option>
					))}
				</select>

				{/* SUBCATEGORY */}
				<select
					value={subCategoryId}
					onChange={(e) => setSubCategoryId(e.target.value)}
					className='border rounded-xl px-3 py-2'
				>
					<option value=''>All Sub Categories</option>

					{subCategories
						.filter((sub) => !categoryId || sub.category_id === Number(categoryId))
						.map((sub: any) => (
							<option
								key={sub.id}
								value={sub.id}
							>
								{sub.name}
							</option>
						))}
				</select>

				{/* ACCOUNT */}
				<select
					value={accountId}
					onChange={(e) => setAccountId(e.target.value)}
					className='border rounded-xl px-3 py-2'
				>
					<option value=''>All Accounts</option>

					{accounts.map((acc: any) => (
						<option
							key={acc.id}
							value={acc.id}
						>
							{acc.name}
						</option>
					))}
				</select>

				<button
					onClick={onApply}
					className='bg-blue-600 text-white px-4 py-2 rounded-xl'
				>
					Apply Filters
				</button>
				{/* RESET */}
				<button
					onClick={onReset}
					className='bg-gray-100 hover:bg-gray-200 rounded-xl flex items-center justify-center gap-2 px-4 py-2'
				>
					<RotateCcw size={16} />
					Reset
				</button>
			</div>
		</div>
	);
}
