import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Loader2, ArrowLeft } from 'lucide-react';
import toast from 'react-hot-toast';
import { getInvoiceById, getInvoiceDocument, type DocumentView } from '../services/api';
import DocumentReview, { type FieldLocation } from '../components/DocumentReview';

/** Rebuild the grouped invoice shape from the flat database rows (invoices saved before extracted_data existed). */
function fromDatabaseRows(response: any) {
  return {
    supplier: response.suppliers ?? {},
    invoice_info: {
      invoice_number: response.invoice_number,
      invoice_date: response.invoice_date,
      due_date: response.due_date,
      currency: response.currency,
      payment_terms: response.payment_terms,
      purchase_order: response.purchase_order,
    },
    totals: {
      subtotal: response.subtotal,
      tax_amount: response.tax_amount,
      discount: response.discount,
      shipping: response.shipping,
      total_amount: response.total_amount,
      amount_due: response.amount_due,
    },
    notes: response.notes,
    line_items: response.items || [],
    bill_to: response.addresses?.find((a: any) => a.address_type === 'bill_to') || null,
    ship_to: response.addresses?.find((a: any) => a.address_type === 'ship_to') || null,
  };
}

export default function InvoiceDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [invoice, setInvoice] = useState<any>(null);
  const [data, setData] = useState<any>(null);
  const [documentView, setDocumentView] = useState<DocumentView | null>(null);
  const [documentError, setDocumentError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    (async () => {
      setIsLoading(true);
      setInvoice(null);
      setData(null);
      setDocumentView(null);
      setDocumentError(null);
      setNotFound(false);
      try {
        const response = await getInvoiceById(id);
        if (cancelled) return;
        setInvoice(response);
        setData(response.extracted_data ?? fromDatabaseRows(response));

        if (response.document_id) {
          try {
            const doc = await getInvoiceDocument(id);
            if (!cancelled) setDocumentView(doc);
          } catch (err: any) {
            if (!cancelled) setDocumentError(err?.response?.data?.detail || 'Could not load the original document.');
          }
        }
      } catch (err: any) {
        if (cancelled) return;
        setNotFound(err?.response?.status === 404);
        toast.error('Failed to load invoice details');
        console.error(err);
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [id]);

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center py-20">
        <Loader2 className="animate-spin text-blue-500 mb-4" size={40} />
      </div>
    );
  }

  if (!data) {
    return (
      <div className="text-center py-20 space-y-4">
        <h2 className="text-2xl font-bold text-gray-800">{notFound ? 'Invoice not found' : 'Could not load this invoice'}</h2>
        <button onClick={() => navigate('/history')} className="text-blue-600 hover:underline">
          Go back to history
        </button>
      </div>
    );
  }

  const locations: FieldLocation[] = invoice?.field_locations ?? data.field_locations ?? [];
  const warnings: string[] = invoice?.warnings ?? data.warnings ?? [];

  return (
    <div className="space-y-3">
      <button
        onClick={() => navigate('/history')}
        className="flex items-center space-x-2 text-gray-500 hover:text-blue-600 transition-colors font-medium"
      >
        <ArrowLeft size={18} />
        <span>Back to History</span>
      </button>

      <DocumentReview
        data={data}
        locations={locations}
        warnings={warnings}
        document={documentView}
        documentError={documentError}
        modelUsed={invoice?.model_used}
        title={invoice?.original_filename || documentView?.filename}
      />
    </div>
  );
}
