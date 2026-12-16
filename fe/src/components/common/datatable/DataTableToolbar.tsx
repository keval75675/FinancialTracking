import { Download, Plus } from "lucide-react";

interface Props {
	searchText?: string;
	onSearch?: (value: string) => void;
	onAdd?: () => void;
	onExport?: () => void;
	selectedCount?: number;
	onDeleteSelected?: () => void;
	pageName?: string;
	pageDescription?: string;
}

export default function DataTableToolbar({
	searchText,
	onSearch,
	onAdd,
	onExport,
	selectedCount,
	onDeleteSelected,
	pageName,
	pageDescription,
}: Props) {
	return (
		<div className='bg-white rounded-2xl shadow p-4 mb-4'>
			<div className='flex flex-wrap justify-between items-center gap-3'>
				<div>
					<h1 className='text-2xl font-semibold'>{pageName}</h1>
					<p className='text-gray-500 text-sm'>{pageDescription}</p>
				</div>

				<div className='flex gap-2'>
					<button
						onClick={() => {
							onAdd?.();
						}}
						className=' bg-blue-600 text-white px-4 py-2 rounded-xl flex items-center gap-2'
					>
						<Plus size={18} />
						Add
					</button>
					{selectedCount !== undefined && selectedCount > 0 && (
						<>
							<button
								onClick={onDeleteSelected}
								className='bg-red-600 text-white px-3 py-2 rounded-lg'
							>
								Delete Selected
							</button>
						</>
					)}

					<div className='relative'>
						<button
							onClick={() => onExport?.()}
							className=' bg-purple-600 text-white px-4 py-2 rounded-xl flex items-center gap-2'
						>
							<Download size={18} />
							Export
						</button>
					</div>
				</div>
			</div>
		</div>
	);
}
