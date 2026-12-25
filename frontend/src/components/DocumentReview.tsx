import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  ZoomIn, ZoomOut, ChevronLeft, ChevronRight, Maximize2, ExternalLink, Download, CheckCircle2,
  AlertTriangle, Eye, EyeOff, Building2, FileText, MapPin, Truck, List, Calculator, StickyNote, ChevronDown,
} from 'lucide-react';
import type { DocumentView } from '../services/api';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface Box { x0: number; y0: number; x1: number; y1: number }

export interface FieldLocation {
  field: string;
  page: number;
  box: Box | null;
  source_text: string | null;
}

interface Target {
  page: number;          // 1-based
  box: Box | null;       // union of the matching boxes on that page
  sourceText: string | null;
}

interface Props {
  data: any;
  locations: FieldLocation[];
  warnings: string[];
  document: DocumentView | null;
  documentError?: string | null;
  modelUsed?: string | null;
  title?: string;
}

const ZOOM_STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2];

// Section accent colors (row marker, document box and arrow share the color).
const ACCENTS: Record<string, string> = {
  supplier: '#7c3aed',
  invoice_info: '#16a34a',
  bill_to: '#2563eb',
  ship_to: '#0891b2',
  line_items: '#ea580c',
  totals: '#9333ea',
  notes: '#64748b',
};
const accentFor = (path: string) => ACCENTS[path.split('.')[0]] ?? '#2563eb';

// ─── Helpers ──────────────────────────────────────────────────────────────────

/** Locations for `path` itself or any field under it, merged into one box on the first page found. */
function resolveTarget(path: string, locations: FieldLocation[]): Target | null {
  const matches = locations.filter(l => l.field === path || l.field.startsWith(path + '.'));
  if (matches.length === 0) return null;
  const withBox = matches.filter(m => m.box);
  const page = (withBox[0] ?? matches[0]).page;
  const boxes = withBox.filter(m => m.page === page).map(m => m.box!) ;
  const box = boxes.length
    ? {
        x0: Math.min(...boxes.map(b => b.x0)),
        y0: Math.min(...boxes.map(b => b.y0)),
        x1: Math.max(...boxes.map(b => b.x1)),
        y1: Math.max(...boxes.map(b => b.y1)),
      }
    : null;
  const exact = matches.find(m => m.field === path);
  return { page, box, sourceText: (exact ?? matches[0]).source_text };
}

function formatMoney(value: any, currency?: string | null) {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  if (Number.isNaN(n)) return String(value);
  try {
    if (currency && /^[A-Z]{3}$/.test(currency)) {
      return new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(n);
    }
  } catch { /* unknown currency code */ }
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatAddress(a: any): string | null {
  if (!a) return null;
  const cityLine = [a.city, a.state].filter(Boolean).join(', ') + (a.zip_code ? ` ${a.zip_code}` : '');
  const lines = [a.company_name, a.address_line, cityLine.trim(), a.country].filter(Boolean);
  return lines.length ? lines.join('\n') : null;
}

function findInText(text: string, needles: (string | null | undefined)[]): [number, number] | null {
  const lower = text.toLowerCase();
  for (const n of needles) {
    if (!n) continue;
    const idx = lower.indexOf(String(n).toLowerCase().trim());
    if (idx >= 0 && String(n).trim()) return [idx, idx + String(n).trim().length];
  }
  return null;
}

// ─── Arrow overlay ────────────────────────────────────────────────────────────

interface ArrowGeom { d: string; ex: number; ey: number; color: string }

function useArrow(
  activePath: string | null,
  rowEls: React.MutableRefObject<Record<string, HTMLElement | null>>,
  targetEl: React.MutableRefObject<HTMLElement | null>,
  viewerEl: React.MutableRefObject<HTMLElement | null>,
): ArrowGeom | null {
  const [geom, setGeom] = useState<ArrowGeom | null>(null);

  useEffect(() => {
    setGeom(null); // drop the previous field's arrow right away
    if (!activePath) return;
    let raf = 0;
    let last = '';
    const tick = () => {
      const row = rowEls.current[activePath];
      const target = targetEl.current;
      const viewer = viewerEl.current;
      let next: ArrowGeom | null = null;
      if (row && target && viewer) {
        const r = row.getBoundingClientRect();
        const t = target.getBoundingClientRect();
        const v = viewer.getBoundingClientRect();
        const visible = t.bottom > v.top && t.top < v.bottom && t.right > v.left && t.left < v.right;
        if (visible && r.height > 0) {
          const sx = r.left - 6;
          const sy = r.top + r.height / 2;
          const ex = Math.min(t.right, v.right) + 6;
          const ey = Math.max(v.top + 4, Math.min(v.bottom - 4, t.top + t.height / 2));
          const dx = Math.max(40, (sx - ex) / 2);
          next = { d: `M ${sx} ${sy} C ${sx - dx} ${sy}, ${ex + dx} ${ey}, ${ex} ${ey}`, ex, ey, color: accentFor(activePath) };
        }
      }
      const key = next ? next.d : '';
      if (key !== last) { last = key; setGeom(next); }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [activePath, rowEls, targetEl, viewerEl]);

  return geom;
}

// ─── Rows (module level so hovering doesn't remount them) ────────────────────

interface ReviewCtx {
  activePath: string | null;
  hasLocation: (path: string) => boolean;
  hoverProps: (path: string) => {
    ref: (el: HTMLElement | null) => void;
    onMouseEnter: () => void;
    onMouseLeave: () => void;
  };
}
const ReviewContext = React.createContext<ReviewCtx | null>(null);
const useReview = () => React.useContext(ReviewContext)!;

function Row({ label, value, path, emphasize = false }: { label: string; value: string | null | undefined; path: string; emphasize?: boolean }) {
  const { activePath, hasLocation, hoverProps } = useReview();
  const active = activePath === path;
  const locatable = hasLocation(path);
  const color = accentFor(path);
  return (
    <div
      {...hoverProps(path)}
      className={`group flex items-start gap-3 px-4 py-2.5 border-b border-gray-100 last:border-0 transition-colors cursor-default ${
        active ? 'bg-blue-50/70' : 'hover:bg-gray-50'
      }`}
      style={active ? { boxShadow: `inset 3px 0 0 ${color}` } : undefined}
    >
      <span className="w-32 shrink-0 text-sm text-gray-500 pt-0.5">{label}</span>
      <span className={`flex-1 min-w-0 whitespace-pre-line break-words ${emphasize ? 'text-base font-semibold text-gray-900' : 'text-sm text-gray-900 font-medium'}`}>
        {value || <span className="text-gray-300 font-normal">—</span>}
      </span>
      {value ? (
        locatable ? (
          <Eye size={16} className={`shrink-0 mt-0.5 ${active ? '' : 'text-gray-300 group-hover:text-gray-500'}`} style={active ? { color } : undefined} />
        ) : (
          <EyeOff size={16} className="shrink-0 mt-0.5 text-gray-200" aria-label="Location not found in document" />
        )
      ) : null}
    </div>
  );
}

function Section({ icon, title, color, children }: { icon: React.ReactNode; title: string; color: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white overflow-hidden">
      <div className="flex items-center gap-2 px-4 py-2.5 bg-gray-50 border-b border-gray-200">
        <span style={{ color }}>{icon}</span>
        <h3 className="text-sm font-semibold text-gray-800">{title}</h3>
      </div>
      {children}
    </div>
  );
}

// ─── Component ────────────────────────────────────────────────────────────────

export default function DocumentReview({ data, locations, warnings, document, documentError, modelUsed, title }: Props) {
  const [zoom, setZoom] = useState(1);
  const [currentPage, setCurrentPage] = useState(1);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [showAllBoxes, setShowAllBoxes] = useState(true);
  const [expandedItems, setExpandedItems] = useState<Record<number, boolean>>({});

  const viewerRef = useRef<HTMLDivElement | null>(null);
  const pageRefs = useRef<(HTMLDivElement | null)[]>([]);
  const rowRefs = useRef<Record<string, HTMLElement | null>>({});
  const targetRef = useRef<HTMLElement | null>(null);

  const isPages = document?.kind === 'pages' && document.pages.length > 0;
  const isText = document?.kind === 'text' && !!document.text;
  const pageCount = isPages ? document!.pages.length : 1;
  const currency = data?.invoice_info?.currency;

  const target = useMemo(() => (activePath ? resolveTarget(activePath, locations) : null), [activePath, locations]);
  const located = useMemo(() => new Set(locations.map(l => l.field)), [locations]);
  const hasLocation = useCallback(
    (path: string) => located.has(path) || locations.some(l => l.field.startsWith(path + '.')),
    [located, locations],
  );

  const arrow = useArrow(target ? activePath : null, rowRefs, targetRef, viewerRef);

  // Bring the hovered field's location into view.
  useLayoutEffect(() => {
    if (!target) return;
    const el = targetRef.current;
    const viewer = viewerRef.current;
    if (!el || !viewer) return;
    const t = el.getBoundingClientRect();
    const v = viewer.getBoundingClientRect();
    if (t.top < v.top + 8 || t.bottom > v.bottom - 8 || t.left < v.left || t.right > v.right) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
    }
  }, [target, activePath]);

  const onViewerScroll = () => {
    const viewer = viewerRef.current;
    if (!viewer || !isPages) return;
    const mid = viewer.getBoundingClientRect().top + viewer.clientHeight / 3;
    let page = 1;
    pageRefs.current.forEach((el, i) => {
      if (el && el.getBoundingClientRect().top <= mid) page = i + 1;
    });
    setCurrentPage(page);
  };

  const goToPage = (page: number) => {
    const p = Math.min(Math.max(page, 1), pageCount);
    pageRefs.current[p - 1]?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    setCurrentPage(p);
  };

  const zoomBy = (dir: 1 | -1) => {
    const idx = ZOOM_STEPS.findIndex(z => z >= zoom - 1e-6);
    const next = ZOOM_STEPS[Math.min(Math.max(idx + dir, 0), ZOOM_STEPS.length - 1)];
    setZoom(next);
  };

  const exportJson = () => {
    const blob = new Blob([JSON.stringify({ ...data, field_locations: locations, warnings }, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = window.document.createElement('a');
    a.href = url;
    a.download = `${data?.invoice_info?.invoice_number || 'invoice'}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  // ─── Row building blocks ────────────────────────────────────────────────────

  const hoverProps = useCallback((path: string) => ({
    ref: (el: HTMLElement | null) => { rowRefs.current[path] = el; },
    onMouseEnter: () => setActivePath(path),
    onMouseLeave: () => setActivePath(p => (p === path ? null : p)),
  }), []);
  const ctx = useMemo<ReviewCtx>(() => ({ activePath, hasLocation, hoverProps }), [activePath, hasLocation, hoverProps]);

  // ─── Document side ──────────────────────────────────────────────────────────

  const renderPageBoxes = (pageNo: number) => {
    const boxes: React.ReactNode[] = [];
    if (showAllBoxes) {
      for (const loc of locations) {
        if (loc.page !== pageNo || !loc.box) continue;
        const b = loc.box;
        boxes.push(
          <div
            key={`all-${loc.field}`}
            onMouseEnter={() => rowRefs.current[loc.field] && setActivePath(loc.field)}
            onMouseLeave={() => setActivePath(p => (p === loc.field ? null : p))}
            className="absolute rounded-sm transition-opacity"
            style={{
              left: `${b.x0 * 100}%`, top: `${b.y0 * 100}%`,
              width: `${(b.x1 - b.x0) * 100}%`, height: `${(b.y1 - b.y0) * 100}%`,
              border: `1px solid ${accentFor(loc.field)}55`,
              background: `${accentFor(loc.field)}0d`,
            }}
          />,
        );
      }
    }
    if (target && target.page === pageNo && target.box && activePath) {
      const b = target.box;
      const color = accentFor(activePath);
      const pad = 0.004;
      boxes.push(
        <div
          key="active"
          ref={el => { targetRef.current = el; }}
          className="absolute rounded pointer-events-none"
          style={{
            left: `${(b.x0 - pad) * 100}%`, top: `${(b.y0 - pad) * 100}%`,
            width: `${(b.x1 - b.x0 + 2 * pad) * 100}%`, height: `${(b.y1 - b.y0 + 2 * pad) * 100}%`,
            border: `2px solid ${color}`,
            background: `${color}22`,
            boxShadow: `0 0 0 4px ${color}22`,
          }}
        />,
      );
    }
    return boxes;
  };

  const renderTextDocument = () => {
    const text = document!.text!;
    let range: [number, number] | null = null;
    if (activePath && target) {
      const value = activePath.split('.').reduce((acc: any, k) => (acc == null ? acc : acc[k]), data);
      range = findInText(text, [target.sourceText, typeof value === 'object' ? null : value]);
    }
    if (!range) {
      targetRef.current = null;
      return <pre className="whitespace-pre-wrap font-mono text-[13px] leading-6 text-gray-800">{text}</pre>;
    }
    const color = accentFor(activePath!);
    return (
      <pre className="whitespace-pre-wrap font-mono text-[13px] leading-6 text-gray-800">
        {text.slice(0, range[0])}
        <mark
          ref={el => { targetRef.current = el; }}
          className="rounded px-0.5"
          style={{ background: `${color}33`, outline: `2px solid ${color}`, color: 'inherit' }}
        >
          {text.slice(range[0], range[1])}
        </mark>
        {text.slice(range[1])}
      </pre>
    );
  };

  if (!target || !target.box) {
    if (!isText) targetRef.current = null;
  }

  // ─── Render ─────────────────────────────────────────────────────────────────

  const info = data?.invoice_info ?? {};
  const supplier = data?.supplier ?? {};
  const totals = data?.totals ?? {};
  const items: any[] = data?.line_items ?? [];

  return (
    <ReviewContext.Provider value={ctx}>
    <div className="flex flex-col lg:h-[calc(100vh-7rem)] lg:min-h-[600px] rounded-2xl border border-gray-200 bg-white shadow-sm overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-5 py-3 bg-slate-800 text-white">
        <div className="flex items-center gap-3 min-w-0">
          <FileText size={20} className="text-blue-300 shrink-0" />
          <span className="font-semibold truncate">{title || document?.filename || 'Invoice review'}</span>
        </div>
        <div className="flex items-center gap-2">
          {document?.original_url && (
            <a href={document.original_url} target="_blank" rel="noreferrer"
               className="inline-flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-md bg-white/10 hover:bg-white/20">
              <ExternalLink size={15} /> Original
            </a>
          )}
          <button onClick={exportJson} className="inline-flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-md bg-white/10 hover:bg-white/20">
            <Download size={15} /> Export
          </button>
        </div>
      </div>

      <div className="flex flex-col lg:flex-row flex-1 min-h-0">
        {/* Thumbnails */}
        {isPages && pageCount > 1 && (
          <div className="hidden lg:flex flex-col gap-3 w-28 shrink-0 overflow-y-auto border-r border-gray-200 bg-gray-50 p-3">
            {document!.pages.map((p, i) => (
              <button key={i} onClick={() => goToPage(i + 1)} className="flex flex-col items-center gap-1">
                <img src={p.url ?? ''} alt={`Page ${i + 1}`}
                     className={`w-full rounded border-2 bg-white ${currentPage === i + 1 ? 'border-blue-500' : 'border-transparent'}`} />
                <span className="text-xs text-gray-500">{i + 1}</span>
              </button>
            ))}
          </div>
        )}

        {/* Document viewer */}
        <div className="flex flex-col h-[60vh] lg:h-auto lg:flex-[1.15] min-w-0 border-r border-gray-200 bg-slate-100">
          {isPages && (
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 bg-white border-b border-gray-200">
              <div className="flex items-center gap-1">
                <button onClick={() => zoomBy(-1)} className="p-1.5 rounded hover:bg-gray-100 text-gray-600" title="Zoom out"><ZoomOut size={18} /></button>
                <button onClick={() => zoomBy(1)} className="p-1.5 rounded hover:bg-gray-100 text-gray-600" title="Zoom in"><ZoomIn size={18} /></button>
                <select value={zoom} onChange={e => setZoom(Number(e.target.value))}
                        className="ml-1 text-sm border border-gray-200 rounded px-1.5 py-1 bg-white">
                  {ZOOM_STEPS.map(z => <option key={z} value={z}>{Math.round(z * 100)}%</option>)}
                </select>
              </div>
              <div className="flex items-center gap-1 text-sm text-gray-600">
                <button onClick={() => goToPage(currentPage - 1)} disabled={currentPage <= 1} className="p-1.5 rounded hover:bg-gray-100 disabled:opacity-30"><ChevronLeft size={18} /></button>
                <span className="tabular-nums">{currentPage} / {pageCount}</span>
                <button onClick={() => goToPage(currentPage + 1)} disabled={currentPage >= pageCount} className="p-1.5 rounded hover:bg-gray-100 disabled:opacity-30"><ChevronRight size={18} /></button>
              </div>
              <div className="flex items-center gap-1">
                <button onClick={() => setShowAllBoxes(v => !v)}
                        className={`text-xs px-2 py-1 rounded border ${showAllBoxes ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-gray-200 text-gray-500'}`}
                        title="Outline every field found in the document">
                  Field outlines
                </button>
                <button onClick={() => setZoom(1)} className="p-1.5 rounded hover:bg-gray-100 text-gray-600" title="Fit width"><Maximize2 size={17} /></button>
              </div>
            </div>
          )}

          <div ref={viewerRef} onScroll={onViewerScroll} className="flex-1 overflow-auto p-5">
            {isPages && (
              <div className="mx-auto space-y-5" style={{ width: `${zoom * 100}%` }}>
                {document!.pages.map((p, i) => (
                  <div key={i} ref={el => { pageRefs.current[i] = el; }} className="relative bg-white shadow-md">
                    {p.url ? (
                      <img src={p.url} alt={`Page ${i + 1}`} width={p.width} height={p.height} className="block w-full h-auto select-none" draggable={false} />
                    ) : (
                      <div className="aspect-[1/1.3] flex items-center justify-center text-gray-400 text-sm">Page image unavailable</div>
                    )}
                    {renderPageBoxes(i + 1)}
                  </div>
                ))}
              </div>
            )}
            {isText && <div className="bg-white shadow-md rounded p-6">{renderTextDocument()}</div>}
            {!isPages && !isText && (
              <div className="h-full flex flex-col items-center justify-center text-center text-gray-500 px-6">
                <FileText size={40} className="text-gray-300 mb-3" />
                <p className="font-medium">Original document not available</p>
                <p className="text-sm mt-1">{documentError || 'This invoice was saved before documents were stored.'}</p>
              </div>
            )}
          </div>
        </div>

        {/* Extracted data */}
        <div className="lg:flex-1 min-w-0 lg:overflow-y-auto bg-gray-50/60 p-4 space-y-4">
          <div className="flex items-start justify-between">
            <div>
              <h2 className="text-lg font-bold text-gray-900">Extracted Data</h2>
              <div className="flex items-center gap-1.5 text-sm text-green-700 mt-0.5">
                <CheckCircle2 size={16} /> Data extracted successfully
                {modelUsed && <span className="text-gray-400 font-mono text-xs ml-1">· {modelUsed}</span>}
              </div>
            </div>
          </div>

          {warnings.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-amber-800">
                <AlertTriangle size={16} /> Please review ({warnings.length})
              </div>
              <ul className="mt-1.5 space-y-1 text-sm text-amber-800 list-disc pl-6">
                {warnings.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
            </div>
          )}

          <Section icon={<FileText size={16} />} title="Invoice" color={ACCENTS.invoice_info}>
            <Row label="Invoice Number" value={info.invoice_number} path="invoice_info.invoice_number" />
            <Row label="Invoice Date" value={info.invoice_date} path="invoice_info.invoice_date" />
            <Row label="Due Date" value={info.due_date} path="invoice_info.due_date" />
            <Row label="Currency" value={info.currency} path="invoice_info.currency" />
            <Row label="Payment Terms" value={info.payment_terms} path="invoice_info.payment_terms" />
            <Row label="Purchase Order" value={info.purchase_order} path="invoice_info.purchase_order" />
          </Section>

          <Section icon={<Building2 size={16} />} title="Supplier" color={ACCENTS.supplier}>
            <Row label="Name" value={supplier.name} path="supplier.name" />
            <Row label="Address" value={supplier.address} path="supplier.address" />
            <Row label="Tax ID" value={supplier.tax_id} path="supplier.tax_id" />
            <Row label="Phone" value={supplier.phone} path="supplier.phone" />
            <Row label="Email" value={supplier.email} path="supplier.email" />
          </Section>

          <div className="grid xl:grid-cols-2 gap-4">
            <Section icon={<MapPin size={16} />} title="Bill To" color={ACCENTS.bill_to}>
              <Row label="Address" value={formatAddress(data?.bill_to)} path="bill_to" />
            </Section>
            <Section icon={<Truck size={16} />} title="Ship To" color={ACCENTS.ship_to}>
              <Row label="Address" value={formatAddress(data?.ship_to)} path="ship_to" />
            </Section>
          </div>

          <Section icon={<List size={16} />} title={`Items (${items.length})`} color={ACCENTS.line_items}>
            {items.length === 0 && <div className="px-4 py-3 text-sm text-gray-400">No line items</div>}
            {items.map((item, i) => {
              const base = `line_items.${i}`;
              const rowActive = activePath?.startsWith(base + '.') || activePath === base;
              const cell = (field: string, content: React.ReactNode, cls: string) => {
                const path = `${base}.${field}`;
                const active = activePath === path;
                return (
                  <span
                    {...hoverProps(path)}
                    className={`${cls} rounded px-1 -mx-1 ${active ? 'bg-orange-100 ring-1 ring-orange-400' : ''}`}
                  >
                    {content ?? <span className="text-gray-300">—</span>}
                  </span>
                );
              };
              return (
                <div key={i} className={`border-b border-gray-100 last:border-0 ${rowActive ? 'bg-orange-50/50' : ''}`}>
                  <div {...hoverProps(base)} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                    <button onClick={() => setExpandedItems(e => ({ ...e, [i]: !e[i] }))} className="text-gray-400 hover:text-gray-600">
                      {expandedItems[i] ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                    </button>
                    {cell('description', item.description, 'flex-1 min-w-0 truncate text-gray-900 font-medium')}
                    {cell('quantity', item.quantity != null ? Number(item.quantity).toLocaleString() : null, 'w-12 text-right tabular-nums text-gray-700')}
                    {cell('unit_price', formatMoney(item.unit_price, currency), 'w-24 text-right tabular-nums text-gray-700')}
                    {cell('total_price', formatMoney(item.total_price, currency), 'w-24 text-right tabular-nums font-semibold text-gray-900')}
                  </div>
                  {expandedItems[i] && (
                    <div className="pl-11 pr-4 pb-2.5 grid grid-cols-3 gap-2 text-xs text-gray-500">
                      <div>Code: {cell('item_code', item.item_code, 'text-gray-800')}</div>
                      <div>Unit: {cell('unit', item.unit, 'text-gray-800')}</div>
                      <div>Tax rate: {cell('tax_rate', item.tax_rate != null ? `${item.tax_rate}%` : null, 'text-gray-800')}</div>
                    </div>
                  )}
                </div>
              );
            })}
          </Section>

          <Section icon={<Calculator size={16} />} title="Totals" color={ACCENTS.totals}>
            <Row label="Subtotal" value={formatMoney(totals.subtotal, currency)} path="totals.subtotal" />
            <Row label="Tax" value={formatMoney(totals.tax_amount, currency)} path="totals.tax_amount" />
            {totals.discount != null && <Row label="Discount" value={formatMoney(totals.discount, currency)} path="totals.discount" />}
            {totals.shipping != null && <Row label="Shipping" value={formatMoney(totals.shipping, currency)} path="totals.shipping" />}
            <Row label="Total" value={formatMoney(totals.total_amount, currency)} path="totals.total_amount" emphasize />
            {totals.amount_due != null && <Row label="Amount Due" value={formatMoney(totals.amount_due, currency)} path="totals.amount_due" />}
          </Section>

          {data?.notes && (
            <Section icon={<StickyNote size={16} />} title="Notes" color={ACCENTS.notes}>
              <Row label="Notes" value={data.notes} path="notes" />
            </Section>
          )}

          <p className="text-xs text-gray-400 text-center pb-2">
            Hover a field to see where it was read in the document.
          </p>
        </div>
      </div>

      {/* Arrow from the hovered field to its location in the document */}
      {arrow && (
        <svg className="hidden lg:block fixed inset-0 w-screen h-screen pointer-events-none z-50" aria-hidden>
          <defs>
            <marker id="review-arrowhead" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill={arrow.color} />
            </marker>
          </defs>
          <path d={arrow.d} fill="none" stroke="white" strokeWidth={5} strokeLinecap="round" opacity={0.9} />
          <path d={arrow.d} fill="none" stroke={arrow.color} strokeWidth={2.5} strokeLinecap="round" markerEnd="url(#review-arrowhead)" />
        </svg>
      )}
    </div>
    </ReviewContext.Provider>
  );
}
