export const formatSalary = (salary) =>
  salary == null
    ? '–'
    : new Intl.NumberFormat('id-ID', {
        style: 'currency',
        currency: 'IDR',
        maximumFractionDigits: 0,
      }).format(salary);

export const fullName = (row) => [row.first_name, row.last_name].filter(Boolean).join(' ');

export const formatField = (field, value) =>
  field === 'base_salary' ? formatSalary(value) : (value ?? '–');

export const groupBy = (rows, key) => {
  const groups = new Map();
  rows.forEach((row) => {
    const name = row[key] || 'No company';
    groups.set(name, [...(groups.get(name) || []), row]);
  });
  return [...groups];
};
