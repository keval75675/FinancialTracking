import { useEffect, useState } from "react";
import api from "../../services/api";
import DataTable from "../../components/common/datatable/DataTable";
import DataTableToolbar from "../../components/common/datatable/DataTableToolbar";
import { SubCategoryFormModel, SubCategoryModel } from "../../models/subcategory";
import SubCategoryModal from "../../components/settings/SubCategoryModal";

export default function SubCategoriesPage() {
	const [data, setData] = useState([]);
	const [openModal, setOpenModal] = useState(false);
	const [editingSubCategory, setEditingSubCategory] = useState<SubCategoryFormModel | null>(null);
	const [categories, setCategories] = useState([]);

	useEffect(() => {
		loadData();
		loadCategories();
	}, []);

	const loadData = async () => {
		const res = await api.get("/master/subcategories");
		setData(res.data);
	};

	const loadCategories = async () => {
		const res = await api.get("/master/categories");
		setCategories(res.data);
	};

	const columns = [
		{
			key: "name",
			title: "Sub Category",
			sortable: true,
			editable: true,
		},
		{
			key: "category_name",
			title: "Category",
			maxWidth: "450px",
		},
		{
			key: "keywords",
			title: "Keywords",
			maxWidth: "450px",
		},
		{
			key: "actions",
			title: "Actions",
			width: "150px",
			render: (row: any) => (
				<div className=' flex gap-2'>
					<button
						onClick={() => openEdit(row)}
						className='text-blue-600 hover:underline'
					>
						Edit
					</button>

					<button
						onClick={() => deleteSubCategory(row.id)}
						className='text-red-600 hover:underline'
					>
						Delete
					</button>
				</div>
			),
		},
	];

	const openAdd = () => {
		setEditingSubCategory(null);
		setOpenModal(true);
	};

	const openEdit = (row: SubCategoryModel) => {
		setEditingSubCategory({
			id: row.id,
			name: row.name,
			category_id: row.category_id,
			keywords: row.keywords,
		});

		setOpenModal(true);
	};

	const saveSubCategory = async (model: SubCategoryFormModel) => {
		if (model.id) {
			await api.put(`/master/subcategories/${model.id}`, model);
		} else {
			await api.post("/master/subcategories", model);
		}
		setOpenModal(false);
		loadData();
	};

	const deleteSubCategory = async (id: number) => {
		if (!window.confirm("Delete subcategory?")) {
			return;
		}
		await api.delete(`/master/subcategories/${id}`);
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
						pageName='Sub Categories'
						pageDescription='Manage your sub categories'
					/>
				}
			/>
			<SubCategoryModal
				open={openModal}
				subcategory={editingSubCategory}
				categories={categories}
				onClose={() => setOpenModal(false)}
				onSave={saveSubCategory}
			/>
		</>
	);
}
