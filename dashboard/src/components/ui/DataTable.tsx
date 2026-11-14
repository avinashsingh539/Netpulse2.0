import { createColumnHelper, flexRender, getCoreRowModel, useReactTable } from '@tanstack/react-table';
import type { ColumnFiltersState, SortingState } from '@tanstack/react-table';

interface DataTableProps {
  data: Record<string, unknown>[];
  columns: Array<{
    header: string;
    accessorKey: string;
    sortable?: boolean;
  }>;
  sorting?: SortingState;
  onSortingChange?: (updater: SortingState | ((prev: SortingState) => SortingState)) => void; onRowClick?: () => void;
}

export function DataTable({
  data,
  columns,
  sorting = [] as SortingState,
  onSortingChange,
}: DataTableProps) {
  const columnHelper = createColumnHelper();
  const tableColumns = columns.map((col) => {
    return columnHelper.accessor(col.accessorKey, {
      header: col.header,
    });
  });

  const table = useReactTable({
    data,
    columns: tableColumns,
    state: { sorting, columnFilters: [] as ColumnFiltersState },
    onSortingChange,
    getCoreRowModel: getCoreRowModel(),
    enableColumnFilters: true,
    manualSorting: true,
  });

  const headerProps = {};
  const cellProps = {};

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          {table.getHeaderGroups().map((headerGroup) => (
            <tr key={headerGroup.id} className="border-b border-[#232C3A]">
              {headerGroup.headers.map((header) => (
                <th
                  key={header.id}
                  className="px-4 py-2 text-left text-[#9AA6B8] uppercase text-xs"
                  {...headerProps}
                >
                  {flexRender(header.column.columnDef.header, header.getContext())}
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id} className="border-b border-[#161D28]">
              {row.getVisibleCells().map((cell) => (
                <td
                  key={cell.id}
                  className="px-4 py-2 text-[#E6EAF0]"
                  {...cellProps}
                >
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default DataTable;
