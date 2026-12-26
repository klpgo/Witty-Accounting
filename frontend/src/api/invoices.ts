import { type ApiErrorDescriptor, readApiError } from './errors'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ??
  '/api'

export type DecimalValue = string | number

export interface InvoiceItem {
  id: number
  item_type: string
  monthly_base_fee_charge_id: number | null
  charging_session_id: number | null
  reversed_invoice_item_id: number | null
  rebills_invoice_item_id: number | null
  position_number: number
  description: string
  session_start: string | null
  session_end: string | null
  station_id: string | null
  energy_total_kwh: DecimalValue | null
  energy_grid_kwh: DecimalValue | null
  energy_pv_kwh: DecimalValue | null
  grid_price_net: DecimalValue | null
  pv_price_net: DecimalValue | null
  cost_grid_net: DecimalValue | null
  cost_pv_net: DecimalValue | null
  net_amount: DecimalValue
  vat_rate: DecimalValue
  vat_amount: DecimalValue
  gross_amount: DecimalValue
}

export interface Invoice {
  id: number
  invoice_number: string | null
  document_type: string
  original_invoice_id: number | null
  cancellation_reason: string | null
  cancelled_at: string | null
  // null, wenn das Kundenkonto gelöscht wurde
  user_id: number | null
  recipient_name: string
  recipient_address: string
  status: string
  issue_date: string | null
  due_date: string | null
  service_period_start: string
  service_period_end: string
  currency: string
  total_net: DecimalValue
  vat_amount: DecimalValue
  total_gross: DecimalValue
  created_at: string
  updated_at: string
  finalized_at: string | null
  pdf_storage_path: string | null
  pdf_sha256: string | null
  pdf_size_bytes: number | null
  pdf_created_at: string | null
  pdf_exported_at: string | null
  pdf_exported_by_user_id: number | null
  pdf_export_remote_path: string | null
  // ohne Umsatzsteuer erstellt (Kleinunternehmer) und Hinweis dazu
  vat_exempt: boolean
  vat_exemption_note: string | null
  // Automatische Abrechnung
  billing_run_id: number | null
  // in_review, on_hold, failed; null bei manuell erstellten Entwürfen
  review_status: ReviewStatus | null
  review_due_date: string | null
  review_notified_at: string | null
  inquiry_at: string | null
  // pending, sent, postal, failed (nach automatischer Finalisierung)
  delivery_status: string | null
  // nur für Administratoren
  notification_error: string | null
  notification_error_code: ApiErrorDescriptor | null
  // Kontaktadresse für Nachfragen (nur bei Entwürfen zur Prüfung)
  review_contact_email: string | null
  // Verknüpfung Rechnung <-> Storno
  // Stornorechnung: Nummer der stornierten Rechnung
  original_invoice_number: string | null
  // Rechnung: zugehörige Stornorechnung (Entwurf nur für Administratoren)
  cancellation_invoice_id: number | null
  cancellation_invoice_number: string | null
  cancellation_status: string | null
  // letzter Versand per E-Mail (UTC)
  email_sent_at: string | null
  // Mahnungen (Zahlungserinnerungen): Anzahl und letzte (UTC)
  reminder_count: number
  last_reminder_at: string | null
  items: InvoiceItem[]
}

export type ReviewStatus = 'in_review' | 'on_hold' | 'failed'

export interface InvoiceInquiryResponse {
  invoice: Invoice
  contact_email: string | null
}

export interface InvoiceEmailResponse {
  recipient_email: string
  subject: string
  sent_at: string | null
}

export interface InvoiceReminderResponse {
  recipient_email: string
  subject: string
  reminder_count: number
  last_reminder_at: string
}

export interface InvoiceExportResponse {
  remote_path: string
  exported_at: string
}

export class InvoiceApiError extends Error {
  readonly status: number

  constructor(
    message: string,
    status: number,
  ) {
    super(message)
    this.name = 'InvoiceApiError'
    this.status = status
  }
}

// since: nur Rechnungen mit Rechnungsdatum ab diesem Tag (Entwürfe immer)
export async function listInvoices(
  accessToken: string,
  signal?: AbortSignal,
  since?: string | null,
): Promise<Invoice[]> {
  const query = since
    ? `?${new URLSearchParams({ since }).toString()}`
    : ''
  const response = await fetch(
    `${API_BASE_URL}/invoices${query}`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      signal,
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as Invoice[]
}

// Ältestes Rechnungsdatum (für „Ältere laden“)
export async function getInvoiceRange(
  accessToken: string,
  signal?: AbortSignal,
): Promise<string | null> {
  const response = await fetch(`${API_BASE_URL}/invoices/range`, {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    signal,
  })

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (
    (await response.json()) as { oldest_issue_date: string | null }
  ).oldest_issue_date
}

export async function getInvoice(
  accessToken: string,
  invoiceId: number,
  signal?: AbortSignal,
): Promise<Invoice> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      signal,
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as Invoice
}

// Erzeugt und archiviert das PDF einer finalisierten Rechnung erneut,
// z. B. wenn die Archivierung beim Finalisieren fehlgeschlagen ist
export async function archiveInvoicePdf(
  accessToken: string,
  invoiceId: number,
): Promise<Invoice> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/archive`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as Invoice
}

export async function downloadInvoicePdf(
  accessToken: string,
  invoiceId: number,
): Promise<Blob> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/pdf`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return response.blob()
}

// Mahnung (Zahlungserinnerung) zur Rechnung per E-Mail
export async function sendInvoiceReminder(
  accessToken: string,
  invoiceId: number,
): Promise<InvoiceReminderResponse> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/send-reminder`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (
    await response.json()
  ) as InvoiceReminderResponse
}

export async function sendInvoiceEmail(
  accessToken: string,
  invoiceId: number,
): Promise<InvoiceEmailResponse> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/send-email`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (
    await response.json()
  ) as InvoiceEmailResponse
}

export async function exportInvoiceSftp(
  accessToken: string,
  invoiceId: number,
): Promise<InvoiceExportResponse> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/export-sftp`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (
    await response.json()
  ) as InvoiceExportResponse
}

export interface InvoiceDraftCreate {
  user_id: number
  service_period_start: string
  service_period_end: string
  // Grundgebühr anteilig für die Tage im Zeitraum
  prorate_base_fee?: boolean
}

export async function createInvoiceDraft(
  accessToken: string,
  payload: InvoiceDraftCreate,
): Promise<Invoice> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/drafts`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as Invoice
}

export interface InvoiceDraftCheckRun {
  id: number
  period_start: string
  period_end: string
  // gleicher Zeitraum wie der Entwurf
  same_period: boolean
}

// Hinweise zum Leistungszeitraum vor dem manuellen Anlegen
export interface InvoiceDraftCheck {
  // Zeitraum noch nicht abgeschlossen
  period_end_in_future: boolean
  // offene Ladevorgänge, die vor dem Zeitraum enden (kämen trotzdem in
  // den Entwurf)
  earlier_sessions: number
  earliest_earlier_session_end: string | null
  existing_draft_id: number | null
  overlapping_runs: InvoiceDraftCheckRun[]
}

export async function checkInvoiceDraft(
  accessToken: string,
  payload: InvoiceDraftCreate,
  signal?: AbortSignal,
): Promise<InvoiceDraftCheck> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/drafts/check`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
      signal,
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as InvoiceDraftCheck
}

export interface InvoiceRegenerateResponse {
  invoice: Invoice
  previous_invoice_id: number
  // Prüf-E-Mail an den Kunden versendet
  review_notified: boolean
}

// Entwurf mit demselben Kunden und Zeitraum neu erstellen
export async function regenerateInvoiceDraft(
  accessToken: string,
  invoiceId: number,
): Promise<InvoiceRegenerateResponse> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/regenerate`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as InvoiceRegenerateResponse
}

export interface InvoiceFinalizeRequest {
  issue_date: string
  // nur bei abweichendem Fälligkeitsdatum; sonst berechnet das Backend es
  // aus dem Zahlungsziel der Einstellungen
  due_date?: string
}

export async function finalizeInvoice(
  accessToken: string,
  invoiceId: number,
  payload: InvoiceFinalizeRequest,
): Promise<Invoice> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/finalize`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as Invoice
}

export interface InvoiceCancellationCreate {
  reason: string
}

export async function createInvoiceCancellation(
  accessToken: string,
  invoiceId: number,
  payload: InvoiceCancellationCreate,
): Promise<Invoice> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/cancellations`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as Invoice
}

export interface InvoiceCancellationFinalize {
  issue_date: string
}

export async function finalizeInvoiceCancellation(
  accessToken: string,
  cancellationId: number,
  payload: InvoiceCancellationFinalize,
): Promise<Invoice> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${cancellationId}/cancellation/finalize`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as Invoice
}

export async function deleteInvoiceDraft(
  accessToken: string,
  invoiceId: number,
): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}`,
    {
      method: 'DELETE',
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }
}

// Ansicht eines Entwurfs als PDF (Wasserzeichen, ohne Nummer und Girocode)
export async function downloadInvoiceDraftPdf(
  accessToken: string,
  invoiceId: number,
): Promise<Blob> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/draft-pdf`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return response.blob()
}

// "Nachfrage zum Rechnungsentwurf": Entwurf zurückstellen
export async function requestInvoiceInquiry(
  accessToken: string,
  invoiceId: number,
): Promise<InvoiceInquiryResponse> {
  const response = await fetch(
    `${API_BASE_URL}/invoices/${invoiceId}/inquiry`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  )

  if (!response.ok) {
    throw new InvoiceApiError(
      await readApiError(response),
      response.status,
    )
  }

  return (await response.json()) as InvoiceInquiryResponse
}
