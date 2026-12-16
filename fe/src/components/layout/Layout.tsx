import Sidebar from "./Sidebar";
import Navbar from "./Navbar";

export default function Layout({ children }: any) {
	return (
		<div className='flex h-screen bg-gray-100'>
			<Sidebar />

			<div className='flex-1 flex flex-col'>
				<Navbar />
				<div className='p-6 overflow-auto'>{children}</div>
			</div>
		</div>
	);
}
