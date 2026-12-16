import { useEffect, useState } from "react";
import api from "../../services/api";
import DataTable from "../../components/common/datatable/DataTable";
import DataTableToolbar from "../../components/common/datatable/DataTableToolbar";
import { TypeFormModel, TypeModel } from "../../models/type";
import TypeModal from "../../components/settings/TypeModal";

export default function TypePage() {
	const [data, setData] = useState([]);
	const [openModal, setOpenModal] = useState(false);
	const [editingType, setEditingType] = useState<TypeFormModel | null>(null);

	useEffect(() => {
		loadData();
	}, []);

	const loadData = async () => {
		const res = await api.get("/master/types");
		setData(res.data);
	};

	const columns = [
		{
			key: "name",
			title: "Type",
			sortable: true,
			editable: true,
		},
		{
			key: "is_system",
			title: "Is System",
			maxWidth: "450px",
		},
		{
			key: "actions",
			title: "Actions",
			width: "150px",
			render: (row: any) => {
				return !row.is_system ? (
					<div className=' flex gap-2'>
						<button
							onClick={() => openEdit(row)}
							className='text-blue-600 hover:underline'
						>
							Edit
						</button>

						<button
							onClick={() => deleteType(row.id)}
							className='text-red-600 hover:underline'
						>
							Delete
						</button>
					</div>
				) : (
					<>System Defined</>
				);
			},
		},
	];

	const openAdd = () => {
		setEditingType(null);
		setOpenModal(true);
	};

	const openEdit = (row: TypeModel) => {
		setEditingType({
			id: row.id,
			name: row.name,
		});

		setOpenModal(true);
	};

	const saveType = async (model: TypeFormModel) => {
		if (model.id) {
			await api.put(`/master/types/${model.id}`, model);
		} else {
			await api.post("/master/types", model);
		}
		setOpenModal(false);
		loadData();
	};

	const deleteType = async (id: number) => {
		if (!window.confirm("Delete type?")) {
			return;
		}
		await api.delete(`/master/types/${id}`);
		loadData();
	};
	return (
		<>
			<DataTable
				mode='client'
				data={data}
				columns={columns}
				sortBy='name'
				sortOrder='asc'
				toolbar={
					<DataTableToolbar
						onAdd={() => {
							openAdd();
						}}
						pageName='Type'
						pageDescription='Manage your Transaction Type'
					/>
				}
			/>
			<TypeModal
				open={openModal}
				type={editingType}
				onClose={() => setOpenModal(false)}
				onSave={saveType}
			/>
		</>
	);
}
