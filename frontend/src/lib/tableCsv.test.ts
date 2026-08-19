import { describe, expect, it } from 'vitest';
import { csvFilename, tableToCsv } from './tableCsv';

function tableFrom(html: string): HTMLTableElement {
  const host = document.createElement('div');
  host.innerHTML = html;
  return host.querySelector('table') as HTMLTableElement;
}

describe('tableToCsv', () => {
  it('serialises the header and the rows as rendered', () => {
    const table = tableFrom(`
      <table>
        <thead><tr><th>Objective</th><th>Students</th></tr></thead>
        <tbody><tr><td>Tuple mutability</td><td>7</td></tr></tbody>
      </table>`);
    expect(tableToCsv(table)).toBe('Objective,Students\r\nTuple mutability,7');
  });

  // A count cell renders its number inside a button; the export is of what the
  // manager can see, so the button's text is the value.
  it('takes the text of a cell whose value is a control', () => {
    const table = tableFrom(`
      <table>
        <thead><tr><th>Objective</th><th>Mastered</th></tr></thead>
        <tbody><tr><td>Loops</td><td><button>7</button></td></tr></tbody>
      </table>`);
    expect(tableToCsv(table)).toContain('Loops,7');
  });

  it('quotes a value containing a comma, quote or newline', () => {
    const table = tableFrom(`
      <table>
        <thead><tr><th>Belief</th></tr></thead>
        <tbody><tr><td>thinks "a, b" is one thing</td></tr></tbody>
      </table>`);
    expect(tableToCsv(table)).toContain('"thinks ""a, b"" is one thing"');
  });

  it('collapses the whitespace that markup leaves behind', () => {
    const table = tableFrom(`
      <table>
        <thead><tr><th>Exercise</th></tr></thead>
        <tbody><tr><td>
          Tuple Sorter
          <span>not visible</span>
        </td></tr></tbody>
      </table>`);
    expect(tableToCsv(table)).toContain('Tuple Sorter not visible');
  });

  // Sorting a column reorders the DOM, and the export follows it — what you see
  // is what you get is the whole point of exporting from the rendered table.
  it('follows the order the rows are in', () => {
    const table = tableFrom(`
      <table>
        <thead><tr><th>Objective</th></tr></thead>
        <tbody><tr><td>Zebra</td></tr><tr><td>Alpha</td></tr></tbody>
      </table>`);
    expect(tableToCsv(table)).toBe('Objective\r\nZebra\r\nAlpha');
  });

  it('returns nothing for a table with no rows', () => {
    const table = tableFrom('<table><thead><tr><th>Objective</th></tr></thead><tbody></tbody></table>');
    expect(tableToCsv(table)).toBe('Objective');
  });
});

describe('csvFilename', () => {
  it('names the file after the table and the day', () => {
    expect(csvFilename('Objective Mastery Distribution', new Date('2026-08-19T10:00:00Z')))
      .toBe('objective-mastery-distribution-2026-08-19.csv');
  });

  it('survives punctuation in a section title', () => {
    expect(csvFilename('What students believe — really', new Date('2026-08-19T10:00:00Z')))
      .toBe('what-students-believe-really-2026-08-19.csv');
  });
});
