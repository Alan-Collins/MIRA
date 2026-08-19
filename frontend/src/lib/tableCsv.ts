/**
 * Export a reporting table as CSV, from what is on screen.
 *
 * Exactly one table in the app could leave it before this — the reply-delay
 * gaps — so anything a manager wanted to hand to a colleague got retyped.
 *
 * Serialising the *rendered* table rather than the payload behind it is
 * deliberate: the export then carries the page-level filter, the column sort
 * and the display names a manager is looking at, and there is nothing to keep
 * in step as a table's columns change.
 */

function cellText(cell: Element): string {
  return (cell.textContent ?? '').replace(/\s+/g, ' ').trim();
}

function escape(value: string): string {
  return /[",\r\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
}

export function tableToCsv(table: HTMLTableElement): string {
  const rows = Array.from(table.rows).map((row) =>
    Array.from(row.cells).map((cell) => escape(cellText(cell))).join(','),
  );
  // CRLF: Excel treats a bare LF file as one long line in several locales.
  return rows.join('\r\n');
}

export function csvFilename(title: string, now: Date = new Date()): string {
  const slug = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return `${slug}-${now.toISOString().slice(0, 10)}.csv`;
}

export function downloadCsv(filename: string, csv: string): void {
  // A BOM, so Excel reads it as UTF-8 rather than the local codepage.
  const blob = new Blob([`﻿${csv}`], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
