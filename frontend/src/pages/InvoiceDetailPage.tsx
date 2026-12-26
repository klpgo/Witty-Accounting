import {
  useEffect,
  useState,
} from 'react'
import {
  Link,
  useLocation,
  useNavigate,
  useParams,
} from 'react-router-dom'

import {
  archiveInvoicePdf,
  downloadInvoiceDraftPdf,
  downloadInvoicePdf,
  getInvoice,
  InvoiceApiError,
  deleteInvoiceDraft,
  exportInvoiceSftp,
  regenerateInvoiceDraft,
  sendInvoiceEmail,
  sendInvoiceReminder,
  type Invoice,
} from '../api/invoices'
import { getAccessToken } from '../auth/tokenStorage'
import { useAuth } from '../auth/useAuth'
import InvoiceFinalizeForm from '../components/InvoiceFinalizeForm'
import InvoiceCancellationCreateForm from '../components/InvoiceCancellationCreateForm'
import InvoiceCancellationFinalizeForm from '../components/InvoiceCancellationFinalizeForm'
import InvoiceReviewPanel from '../components/InvoiceReviewPanel'

import {
  getUser,
  UserApiError,
  type User,
} from '../api/users'
import {
  formatDate,
  formatLocalDateTime,
  formatServicePeriod,
  formatUtcDateTime,
} from '../utils/dateFormat'
import {
  formatCurrency,
  formatNumber,
} from '../utils/numberFormat'
import {
  documentTypeLabel,
  invoiceBadge,
} from '../i18n/invoiceLabels'
import { useTranslation } from '../i18n/useTranslation'
import SystemMessage from '../components/SystemMessage'


// Hinweis nach "Entwurf neu erstellen" (über den Navigationszustand an die
// Seite des neuen Entwurfs übergeben)
interface RegeneratedState {
  regeneratedFrom?: number
  reviewNotified?: boolean
  billingRun?: boolean
}

function InvoiceDetailPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const location = useLocation()
  const { invoiceId } = useParams()
  const { user, signOut } = useAuth()
  const isAdmin = user?.is_admin === true

  const numericInvoiceId = Number(invoiceId)

  const [invoice, setInvoice] =
    useState<Invoice | null>(null)

  const [recipient, setRecipient] =
    useState<User | null>(null)

  const [isLoading, setIsLoading] =
    useState(true)

  const [
    errorMessage,
    setErrorMessage,
  ] = useState<string | null>(null)

  const [
    pdfErrorMessage,
    setPdfErrorMessage,
  ] = useState<string | null>(null)

  const [
    pdfSuccessMessage,
    setPdfSuccessMessage,
  ] = useState<string | null>(null)

  const [isArchiving, setIsArchiving] =
    useState(false)

  const [isDeleting, setIsDeleting] =
    useState(false)

  const [isRegenerating, setIsRegenerating] =
    useState(false)

  // Warnung vor dem Löschen eines Entwurfs der automatischen Abrechnung
  const [
    showRunDeleteWarning,
    setShowRunDeleteWarning,
  ] = useState(false)

  const regeneratedState =
    (location.state ?? null) as RegeneratedState | null

  const [
    regenerateSuccessMessage,
    setRegenerateSuccessMessage,
  ] = useState<string | null>(null)

  useEffect(() => {
    if (regeneratedState?.regeneratedFrom === undefined) {
      setRegenerateSuccessMessage(null)
      return
    }

    setRegenerateSuccessMessage(
      t(
        regeneratedState.billingRun !== true
          ? 'invoiceDetail.regenerate.done'
          : regeneratedState.reviewNotified === true
            ? 'invoiceDetail.regenerate.doneReviewSent'
            : 'invoiceDetail.regenerate.doneOnHold',
        { id: regeneratedState.regeneratedFrom },
      ),
    )
    // nur beim Aufruf der Seite des neuen Entwurfs
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.key])

  const [
    deleteErrorMessage,
    setDeleteErrorMessage,
  ] = useState<string | null>(null)

  const [
    isDownloading,
    setIsDownloading,
  ] = useState(false)

  const [isPrinting, setIsPrinting] =
    useState(false)

  const [
    isSendingEmail,
    setIsSendingEmail,
  ] = useState(false)

  const [
    emailErrorMessage,
    setEmailErrorMessage,
  ] = useState<string | null>(null)

  const [
    emailSuccessMessage,
    setEmailSuccessMessage,
  ] = useState<string | null>(null)

  const [
    isSendingReminder,
    setIsSendingReminder,
  ] = useState(false)

  const [isExporting, setIsExporting] =
    useState(false)

  const [
    exportErrorMessage,
    setExportErrorMessage,
  ] = useState<string | null>(null)

  const [
    exportSuccessMessage,
    setExportSuccessMessage,
  ] = useState<string | null>(null)

  useEffect(() => {
    if (
      !Number.isInteger(numericInvoiceId) ||
      numericInvoiceId <= 0
    ) {
      setErrorMessage(
        t('invoiceDetail.invalidId'),
      )
      setIsLoading(false)
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()

      navigate('/login', {
        replace: true,
      })

      return
    }

    const token = accessToken
    const controller = new AbortController()

    async function loadInvoice(): Promise<void> {
      try {
        const loadedInvoice = await getInvoice(
          token,
          numericInvoiceId,
          controller.signal,
        )
        setInvoice(loadedInvoice)

        if (isAdmin && loadedInvoice.user_id !== null) {
          const loadedRecipient = await getUser(
            token,
            loadedInvoice.user_id,
            controller.signal,
          )

          setRecipient(loadedRecipient)
        } else {
          setRecipient(null)
        }
      } catch (error) {
        if (
          error instanceof Error &&
          error.name === 'AbortError'
        ) {
          return
        }

        if (
          error instanceof InvoiceApiError &&
          error.status === 401
        ) {
          signOut()

          navigate('/login', {
            replace: true,
          })

          return
        }

        setErrorMessage(
          error instanceof Error
            ? error.message
            : t('invoiceDetail.loadFailed'),
        )
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false)
        }
      }
    }

    void loadInvoice()

    return () => {
      controller.abort()
    }
  }, [
    isAdmin,
    navigate,
    numericInvoiceId,
    signOut,
  ])

  async function handlePdfDownload(): Promise<void> {
    if (invoice === null) {
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()

      navigate('/login', {
        replace: true,
      })

      return
    }

    setPdfErrorMessage(null)
    setIsDownloading(true)

    try {
      const pdfBlob = await downloadInvoicePdf(
        accessToken,
        invoice.id,
      )

      const baseName =
        invoice.invoice_number ??
        `rechnung-${invoice.id}`

      const fileName =
        `${baseName}.pdf`.replace(
          /[^a-zA-Z0-9._-]/g,
          '-',
        )

      const downloadUrl =
        URL.createObjectURL(pdfBlob)

      const anchor =
        document.createElement('a')

      anchor.href = downloadUrl
      anchor.download = fileName

      document.body.append(anchor)
      anchor.click()
      anchor.remove()

      URL.revokeObjectURL(downloadUrl)
    } catch (error) {
        if (
          (
            error instanceof InvoiceApiError ||
            error instanceof UserApiError
          ) &&
          error.status === 401
        ) {
        signOut()

        navigate('/login', {
          replace: true,
        })

        return
      }

      setPdfErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceDetail.pdf.loadFailed'),
      )
    } finally {
      setIsDownloading(false)
    }
  }

  async function handleDraftPdfDownload(): Promise<void> {
    if (invoice === null) {
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()

      navigate('/login', {
        replace: true,
      })

      return
    }

    setPdfErrorMessage(null)
    setIsDownloading(true)

    try {
      const pdfBlob = await downloadInvoiceDraftPdf(
        accessToken,
        invoice.id,
      )
      const downloadUrl = URL.createObjectURL(pdfBlob)
      const anchor = document.createElement('a')

      anchor.href = downloadUrl
      anchor.download = `rechnungsentwurf-${invoice.id}.pdf`

      document.body.append(anchor)
      anchor.click()
      anchor.remove()

      URL.revokeObjectURL(downloadUrl)
    } catch (error) {
      if (
        error instanceof InvoiceApiError &&
        error.status === 401
      ) {
        signOut()

        navigate('/login', {
          replace: true,
        })

        return
      }

      setPdfErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceReview.draftPdfFailed'),
      )
    } finally {
      setIsDownloading(false)
    }
  }

  function handleFinalized(
    finalizedInvoice: Invoice,
    warning?: string,
    notice?: string,
  ): void {
    setInvoice(finalizedInvoice)
    setPdfSuccessMessage(null)
    setPdfErrorMessage(warning ?? null)
    setEmailErrorMessage(null)
    setEmailSuccessMessage(notice ?? null)
  }

  async function handleArchivePdf(): Promise<void> {
    if (invoice === null) {
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()

      navigate('/login', {
        replace: true,
      })

      return
    }

    setPdfErrorMessage(null)
    setPdfSuccessMessage(null)
    setIsArchiving(true)

    try {
      setInvoice(
        await archiveInvoicePdf(
          accessToken,
          invoice.id,
        ),
      )
      setPdfSuccessMessage(
        t('invoiceDetail.pdf.generated'),
      )
    } catch (error) {
      if (
        error instanceof InvoiceApiError &&
        error.status === 401
      ) {
        signOut()

        navigate('/login', {
          replace: true,
        })

        return
      }

      setPdfErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceDetail.pdf.generateFailed'),
      )
    } finally {
      setIsArchiving(false)
    }
  }

  async function handleEmailSend(): Promise<void> {
    if (
      !isAdmin ||
      invoice === null ||
      invoice.status !== 'finalized' ||
      invoice.pdf_storage_path === null ||
      recipient === null ||
      recipient.invoice_delivery_post
    ) {
      return
    }

    const isCancellation =
      invoice.document_type === 'cancellation'

    const documentNumber =
      invoice.invoice_number ??
      `#${invoice.id}`

    const isPortalNotification =
      !recipient.invoice_delivery_email &&
      !recipient.invoice_delivery_post

    const confirmKey = isPortalNotification
      ? isCancellation
        ? 'invoiceDetail.email.confirmPortalCancellation'
        : 'invoiceDetail.email.confirmPortalInvoice'
      : isCancellation
        ? 'invoiceDetail.email.confirmCancellation'
        : 'invoiceDetail.email.confirmInvoice'

    const confirmed = window.confirm(
      t(confirmKey, { number: documentNumber }) +
        '\n\n' +
        t('invoiceDetail.email.recipient') +
        '\n' +
        `${invoice.recipient_name}\n` +
        recipient.email,
    )

    if (!confirmed) {
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()

      navigate('/login', {
        replace: true,
      })

      return
    }

    setEmailErrorMessage(null)
    setEmailSuccessMessage(null)
    setIsSendingEmail(true)

    try {
      const result = await sendInvoiceEmail(
        accessToken,
        invoice.id,
      )

      setInvoice({
        ...invoice,
        email_sent_at: result.sent_at,
      })

      setEmailSuccessMessage(
        t(
          isPortalNotification
            ? 'invoiceDetail.email.sentPortal'
            : isCancellation
              ? 'invoiceDetail.email.sentCancellation'
              : 'invoiceDetail.email.sentInvoice',
          { email: result.recipient_email },
        ),
      )
    } catch (error) {
      if (
        error instanceof InvoiceApiError &&
        error.status === 401
      ) {
        signOut()

        navigate('/login', {
          replace: true,
        })

        return
      }

      setEmailErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceDetail.email.failed'),
      )
    } finally {
      setIsSendingEmail(false)
    }
  }

  async function handleReminderSend(): Promise<void> {
    if (
      !isAdmin ||
      invoice === null ||
      recipient === null
    ) {
      return
    }

    const documentNumber =
      invoice.invoice_number ??
      `#${invoice.id}`

    const today = new Date()
    const todayIso =
      `${today.getFullYear()}-` +
      `${String(today.getMonth() + 1).padStart(2, '0')}-` +
      `${String(today.getDate()).padStart(2, '0')}`

    const notYetDue =
      invoice.due_date !== null &&
      invoice.due_date >= todayIso

    const confirmed = window.confirm(
      t('invoiceDetail.reminder.confirm', {
        number: documentNumber,
        count: invoice.reminder_count + 1,
      }) +
        (notYetDue
          ? '\n\n' +
            t('invoiceDetail.reminder.notYetDue', {
              date: formatDate(invoice.due_date),
            })
          : '') +
        '\n\n' +
        t('invoiceDetail.email.recipient') +
        '\n' +
        `${invoice.recipient_name}\n` +
        recipient.email,
    )

    if (!confirmed) {
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()

      navigate('/login', {
        replace: true,
      })

      return
    }

    setEmailErrorMessage(null)
    setEmailSuccessMessage(null)
    setIsSendingReminder(true)

    try {
      const result = await sendInvoiceReminder(
        accessToken,
        invoice.id,
      )

      setInvoice({
        ...invoice,
        reminder_count: result.reminder_count,
        last_reminder_at: result.last_reminder_at,
      })

      setEmailSuccessMessage(
        t('invoiceDetail.reminder.sent', {
          count: result.reminder_count,
          email: result.recipient_email,
        }),
      )
    } catch (error) {
      if (
        error instanceof InvoiceApiError &&
        error.status === 401
      ) {
        signOut()

        navigate('/login', {
          replace: true,
        })

        return
      }

      setEmailErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceDetail.reminder.failed'),
      )
    } finally {
      setIsSendingReminder(false)
    }
  }

  async function handlePdfPrint(): Promise<void> {
    if (
      !isAdmin ||
      invoice === null ||
      invoice.status !== 'finalized' ||
      invoice.pdf_storage_path === null ||
      recipient === null ||
      recipient.invoice_delivery_email ||
      !recipient.invoice_delivery_post
    ) {
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()

      navigate('/login', {
        replace: true,
      })

      return
    }

    setPdfErrorMessage(null)
    setIsPrinting(true)

    try {
      const pdfBlob = await downloadInvoicePdf(
        accessToken,
        invoice.id,
      )

      const printUrl = URL.createObjectURL(pdfBlob)
      const printFrame = document.createElement(
        'iframe',
      )

      printFrame.title = t('invoiceDetail.print.frameTitle')
      printFrame.style.position = 'fixed'
      printFrame.style.right = '0'
      printFrame.style.bottom = '0'
      printFrame.style.width = '1px'
      printFrame.style.height = '1px'
      printFrame.style.border = '0'
      printFrame.style.opacity = '0'
      printFrame.style.pointerEvents = 'none'

      await new Promise<void>((resolve, reject) => {
        const loadTimeout = window.setTimeout(() => {
          printFrame.remove()
          URL.revokeObjectURL(printUrl)
          reject(
            new Error(
              t('invoiceDetail.print.openFailed'),
            ),
          )
        }, 15_000)

        printFrame.addEventListener(
          'load',
          () => {
            window.clearTimeout(loadTimeout)

            window.setTimeout(() => {
              try {
                const printWindow =
                  printFrame.contentWindow

                if (printWindow === null) {
                  throw new Error(
                    t('invoiceDetail.print.windowFailed'),
                  )
                }

                printWindow.focus()
                printWindow.print()
                resolve()
              } catch (error) {
                printFrame.remove()
                URL.revokeObjectURL(printUrl)
                reject(error)
              }
            }, 250)
          },
          { once: true },
        )

        printFrame.src = printUrl
        document.body.append(printFrame)
      })

      window.setTimeout(() => {
        printFrame.remove()
        URL.revokeObjectURL(printUrl)
      }, 60_000)
    } catch (error) {
      if (
        error instanceof InvoiceApiError &&
        error.status === 401
      ) {
        signOut()

        navigate('/login', {
          replace: true,
        })

        return
      }

      setPdfErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceDetail.print.failed'),
      )
    } finally {
      setIsPrinting(false)
    }
  }

  async function handleSftpExport(): Promise<void> {
    if (
      !isAdmin ||
      invoice === null ||
      invoice.status !== 'finalized' ||
      invoice.pdf_storage_path === null
    ) {
      return
    }

    const documentNumber =
      invoice.invoice_number ?? `#${invoice.id}`
    const confirmed = window.confirm(
      `PDF ${documentNumber} per SFTP exportieren?`,
    )

    if (!confirmed) {
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()
      navigate('/login', { replace: true })
      return
    }

    setIsExporting(true)
    setExportErrorMessage(null)
    setExportSuccessMessage(null)

    try {
      const result = await exportInvoiceSftp(
        accessToken,
        invoice.id,
      )

      setInvoice((currentInvoice) =>
        currentInvoice === null
          ? null
          : {
              ...currentInvoice,
              pdf_exported_at: result.exported_at,
              pdf_export_remote_path:
                result.remote_path,
            },
      )
      setExportSuccessMessage(
        t('invoiceDetail.exported', { path: result.remote_path }),
      )
    } catch (error) {
      if (
        error instanceof InvoiceApiError &&
        error.status === 401
      ) {
        signOut()
        navigate('/login', { replace: true })
        return
      }

      setExportErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceDetail.exportFailed'),
      )
    } finally {
      setIsExporting(false)
    }
  }

  function handleDeleteDraft(): void {
    if (
      !isAdmin ||
      invoice === null ||
      invoice.status !== 'draft'
    ) {
      return
    }

    // Entwurf der automatischen Abrechnung: Der Lauf rechnet den Kunden
    // nach dem Löschen nicht erneut ab. Neu erstellen anbieten.
    if (
      invoice.document_type === 'invoice' &&
      invoice.billing_run_id !== null
    ) {
      setShowRunDeleteWarning(true)
      return
    }

    const confirmed = window.confirm(
      t(
        invoice.document_type === 'cancellation'
          ? 'invoiceDetail.deleteConfirmCancellation'
          : 'invoiceDetail.deleteConfirmInvoice',
      ),
    )

    if (!confirmed) {
      return
    }

    void performDeleteDraft()
  }

  async function performDeleteDraft(): Promise<void> {
    if (invoice === null) {
      return
    }

    setShowRunDeleteWarning(false)

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()

      navigate('/login', {
        replace: true,
      })

      return
    }

    setDeleteErrorMessage(null)
    setIsDeleting(true)

    try {
      await deleteInvoiceDraft(
        accessToken,
        invoice.id,
      )

      navigate('/invoices', {
        replace: true,
      })
    } catch (error) {
        if (
        error instanceof InvoiceApiError &&
        error.status === 401
      ) {
          signOut()

        navigate('/login', {
          replace: true,
        })

          return
      }

      setDeleteErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceDetail.deleteFailed'),
      )
    } finally {
      setIsDeleting(false)
    }
  }

  async function handleRegenerateDraft(
    confirmFirst: boolean,
  ): Promise<void> {
    if (
      !isAdmin ||
      invoice === null ||
      invoice.status !== 'draft' ||
      invoice.document_type !== 'invoice'
    ) {
      return
    }

    const isRunDraft = invoice.billing_run_id !== null

    if (confirmFirst) {
      const confirmed = window.confirm(
        t('invoiceDetail.regenerate.confirm') +
          (isRunDraft
            ? '\n\n' +
              t(
                invoice.review_status === 'on_hold'
                  ? 'invoiceDetail.regenerate.confirmOnHold'
                  : 'invoiceDetail.regenerate.confirmReview',
              )
            : ''),
      )

      if (!confirmed) {
        return
      }
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      signOut()
      navigate('/login', { replace: true })
      return
    }

    setShowRunDeleteWarning(false)
    setDeleteErrorMessage(null)
    setIsRegenerating(true)

    try {
      const result = await regenerateInvoiceDraft(
        accessToken,
        invoice.id,
      )

      const state: RegeneratedState = {
        regeneratedFrom: result.previous_invoice_id,
        reviewNotified: result.review_notified,
        billingRun: result.invoice.billing_run_id !== null,
      }

      navigate(`/invoices/${result.invoice.id}`, {
        replace: true,
        state,
      })
    } catch (error) {
      if (
        error instanceof InvoiceApiError &&
        error.status === 401
      ) {
        signOut()
        navigate('/login', { replace: true })
        return
      }

      setDeleteErrorMessage(
        error instanceof Error
          ? error.message
          : t('invoiceDetail.regenerate.failed'),
      )
    } finally {
      setIsRegenerating(false)
    }
  }

  if (isLoading) {
    return (
      <div className="page">
        <section className="card">
          <p className="muted">
            {t('invoiceDetail.loading')}
          </p>
        </section>
      </div>
    )
  }

  if (
    errorMessage !== null ||
    invoice === null
  ) {
    return (
      <div className="page">
        <Link
          className="back-link"
          to="/invoices"
        >
          {t('invoiceDetail.back')}
        </Link>

        <section
          className="card form-error"
          role="alert"
        >
          {errorMessage ??
            t('invoiceDetail.notFound')}
        </section>
      </div>
    )
  }

  const hasArchivedPdf =
    invoice.pdf_storage_path !== null

  const isPostalDeliveryOnly =
    isAdmin &&
    recipient?.invoice_delivery_post === true &&
    recipient.invoice_delivery_email === false

  const canSendInvoiceEmail =
    isAdmin &&
    recipient !== null &&
    recipient.invoice_delivery_post === false

  const isPortalDelivery =
    canSendInvoiceEmail &&
    recipient.invoice_delivery_email === false

  // Mahnung: nur zu finalisierten, nicht stornierten Rechnungen mit
  // offenem Betrag; ohne Portal-Zustellung geht das PDF mit
  const canSendReminder =
    isAdmin &&
    recipient !== null &&
    recipient.email.trim() !== '' &&
    invoice.status === 'finalized' &&
    invoice.document_type === 'invoice' &&
    invoice.cancellation_invoice_id === null &&
    Number(invoice.total_gross) > 0

  const reminderNeedsPdf =
    recipient !== null &&
    (recipient.invoice_delivery_email ||
      recipient.invoice_delivery_post)

  return (
    <div className="page invoice-detail-page">
      <div className="detail-header-actions">
        <Link
          className="back-link"
          to="/invoices"
        >
          {t('invoiceDetail.back')}
        </Link>

        {isAdmin &&
          invoice.status === 'draft' &&
          invoice.document_type === 'invoice' &&
          invoice.user_id !== null && (
          <button
            className="button button-secondary"
            type="button"
            title={t('invoiceDetail.regenerate.hint')}
            disabled={isRegenerating || isDeleting}
            onClick={() => {
              void handleRegenerateDraft(true)
            }}
          >
            {isRegenerating
              ? t('invoiceDetail.regenerate.running')
              : t('invoiceDetail.regenerate.button')}
          </button>
        )}

        {isAdmin && invoice.status === 'draft' && (
          <button
            className="button button-danger"
            type="button"
            disabled={isDeleting || isRegenerating}
            onClick={() => {
              handleDeleteDraft()
            }}
          >
            {isDeleting
              ? t('invoiceDetail.deleting')
              : t('invoiceDetail.delete')}
          </button>
        )}

        {canSendInvoiceEmail &&
          invoice.status === 'finalized' &&
          (
          <button
            className="button button-secondary"
            type="button"
            disabled={
              !hasArchivedPdf ||
              isSendingEmail
            }
            onClick={() => {
              void handleEmailSend()
            }}
          >
            {isSendingEmail
              ? t('invoiceDetail.email.sending')
              : isPortalDelivery
                ? t('invoiceDetail.email.sendPortal')
                : t('invoiceDetail.email.send')}
          </button>
        )}

        {canSendReminder && (
          <button
            className="button button-secondary"
            type="button"
            title={t('invoiceDetail.reminder.hint')}
            disabled={
              (reminderNeedsPdf && !hasArchivedPdf) ||
              isSendingReminder
            }
            onClick={() => {
              void handleReminderSend()
            }}
          >
            {isSendingReminder
              ? t('invoiceDetail.reminder.sending')
              : t('invoiceDetail.reminder.send')}
          </button>
        )}

        {isPostalDeliveryOnly &&
          invoice.status === 'finalized' && (
          <button
            className="button button-secondary"
            type="button"
            disabled={
              !hasArchivedPdf ||
              isPrinting
            }
            onClick={() => {
              void handlePdfPrint()
            }}
          >
            {isPrinting
              ? t('invoiceDetail.printing')
              : t('invoiceDetail.print')}
          </button>
        )}

        {isAdmin &&
          invoice.status === 'finalized' && (
          <button
            className="button button-secondary"
            type="button"
            disabled={
              !hasArchivedPdf ||
              isExporting
            }
            onClick={() => {
              void handleSftpExport()
            }}
          >
            {isExporting
              ? t('invoiceDetail.exporting')
              : t('invoiceDetail.export')}
          </button>
        )}

        {isAdmin &&
          invoice.status === 'finalized' &&
          !hasArchivedPdf && (
          <button
            className="button button-primary"
            type="button"
            disabled={isArchiving}
            onClick={() => {
              void handleArchivePdf()
            }}
          >
            {isArchiving
              ? t('invoiceDetail.pdf.generating')
              : t('invoiceDetail.pdf.generate')}
          </button>
        )}

        {invoice.status === 'draft' &&
        invoice.document_type === 'invoice' ? (
          <button
            className="button button-primary"
            type="button"
            disabled={isDownloading}
            onClick={() => {
              void handleDraftPdfDownload()
            }}
          >
            {isDownloading
              ? t('invoiceReview.draftPdfLoading')
              : t('invoiceReview.draftPdf')}
          </button>
        ) : (
          <button
            className="button button-primary"
            type="button"
            disabled={
              !hasArchivedPdf ||
              isDownloading
            }
            onClick={() => {
              void handlePdfDownload()
            }}
          >
            {isDownloading
              ? t('invoiceDetail.pdf.downloading')
              : t('invoiceDetail.pdf.download')}
          </button>
        )}
      </div>

      <header className="page-header">
        <div>
          <p className="eyebrow">
            {documentTypeLabel(
              t,
              invoice.document_type,
            )}
          </p>

          <h1>
            {invoice.invoice_number ??
              t('common.draftNumber', { id: invoice.id })}
          </h1>

          <p className="muted">
            {t('invoiceDetail.recipientLine', { name: invoice.recipient_name })}
          </p>
        </div>

        <span className={invoiceBadge(t, invoice).className}>
          {invoiceBadge(t, invoice).label}
        </span>
      </header>

      <InvoiceReviewPanel
        invoice={invoice}
        isAdmin={isAdmin}
        onChanged={setInvoice}
      />

      <SystemMessage
        kind="error"
        message={deleteErrorMessage}
        onClose={() => {
          setDeleteErrorMessage(null)
        }}
      />

      <SystemMessage
        kind="success"
        message={regenerateSuccessMessage}
        onClose={() => {
          setRegenerateSuccessMessage(null)
          // Hinweis nicht nach einem Neuladen erneut zeigen
          navigate(location.pathname, {
            replace: true,
            state: null,
          })
        }}
      />

      {showRunDeleteWarning && (
        <section
          className="card billing-start-notice billing-start-notice-warning detail-error"
          role="alert"
        >
          <strong>
            {t('invoiceDetail.runDelete.title')}
          </strong>
          <p>{t('invoiceDetail.runDelete.text')}</p>

          <div className="form-actions">
            <button
              className="button button-secondary"
              type="button"
              disabled={isDeleting || isRegenerating}
              onClick={() => {
                setShowRunDeleteWarning(false)
              }}
            >
              {t('invoiceDetail.runDelete.cancel')}
            </button>

            <button
              className="button button-danger"
              type="button"
              disabled={isDeleting || isRegenerating}
              onClick={() => {
                void performDeleteDraft()
              }}
            >
              {isDeleting
                ? t('invoiceDetail.deleting')
                : t('invoiceDetail.runDelete.deleteAnyway')}
            </button>

            <button
              className="button button-primary"
              type="button"
              disabled={isDeleting || isRegenerating}
              onClick={() => {
                void handleRegenerateDraft(false)
              }}
            >
              {isRegenerating
                ? t('invoiceDetail.regenerate.running')
                : t('invoiceDetail.runDelete.regenerate')}
            </button>
          </div>
        </section>
      )}

      {isAdmin &&
        invoice.status === 'finalized' &&
        !hasArchivedPdf &&
        !pdfErrorMessage && (
        <section
          className="form-error detail-error"
          role="status"
        >
          {t('invoiceDetail.pdf.missingHint')}
        </section>
      )}

      <SystemMessage
        kind="error"
        message={pdfErrorMessage}
        onClose={() => {
          setPdfErrorMessage(null)
        }}
      />

      <SystemMessage
        kind="success"
        message={pdfSuccessMessage}
        onClose={() => {
          setPdfSuccessMessage(null)
        }}
      />

      <SystemMessage
        kind="error"
        message={emailErrorMessage}
        onClose={() => {
          setEmailErrorMessage(null)
        }}
      />

      <SystemMessage
        kind="success"
        message={emailSuccessMessage}
        onClose={() => {
          setEmailSuccessMessage(null)
        }}
      />

      <SystemMessage
        kind="error"
        message={exportErrorMessage}
        onClose={() => {
          setExportErrorMessage(null)
        }}
      />

      <SystemMessage
        kind="success"
        message={exportSuccessMessage}
        onClose={() => {
          setExportSuccessMessage(null)
        }}
      />

      <section className="invoice-summary-grid">
        <article className="card">
          <p className="eyebrow">
            {t('invoiceDetail.data.eyebrow')}
          </p>

          <dl className="detail-list">
            <div>
              <dt>{t('invoiceDetail.data.issueDate')}</dt>
              <dd>
                {formatDate(
                  invoice.issue_date,
                )}
              </dd>
            </div>

            <div>
              <dt>{t('invoiceDetail.data.dueDate')}</dt>
              <dd>
                {formatDate(
                  invoice.due_date,
                )}
              </dd>
            </div>

            <div>
              <dt>{t('invoiceDetail.data.servicePeriod')}</dt>
              <dd>
                {formatServicePeriod(
                  invoice.service_period_start,
                  invoice.service_period_end,
                )}
              </dd>
            </div>

            <div>
              <dt>{t('invoiceDetail.data.created')}</dt>
              <dd>
                {formatUtcDateTime(
                  invoice.created_at,
                )}
              </dd>
            </div>

            {invoice.email_sent_at !== null && (
              <div>
                <dt>{t('invoiceDetail.data.sent')}</dt>
                <dd>
                  {formatUtcDateTime(
                    invoice.email_sent_at,
                  )}
                </dd>
              </div>
            )}

            {invoice.reminder_count > 0 && (
              <div>
                <dt>{t('invoiceDetail.data.reminders')}</dt>
                <dd>
                  {t('invoiceDetail.data.remindersValue', {
                    count: invoice.reminder_count,
                    date: formatUtcDateTime(
                      invoice.last_reminder_at,
                    ),
                  })}
                </dd>
              </div>
            )}

            {isAdmin &&
              invoice.pdf_exported_at !== null && (
              <div>
                <dt>{t('invoiceDetail.data.lastExport')}</dt>
                <dd>
                  {formatUtcDateTime(
                    invoice.pdf_exported_at,
                  )}
                  {invoice.pdf_export_remote_path && (
                    <>
                      <br />
                      <span className="muted">
                        {invoice.pdf_export_remote_path}
                      </span>
                    </>
                  )}
                </dd>
              </div>
            )}
          </dl>
        </article>

        <article className="card">
          <p className="eyebrow">
            {t('invoiceDetail.recipient.eyebrow')}
          </p>

          <h2>{invoice.recipient_name}</h2>

          <p className="invoice-address">
            {invoice.recipient_address}
          </p>

          {invoice.user_id === null && (
            <p className="muted">
              {t('invoiceDetail.recipient.deleted')}
            </p>
          )}
        </article>

        <article className="card summary-card">
          <p className="eyebrow">
            {t('invoiceDetail.totals.eyebrow')}
          </p>

          <dl className="detail-list">
            {!invoice.vat_exempt && (
              <>
                <div>
                  <dt>{t('invoiceDetail.totals.net')}</dt>
                  <dd>
                    {formatCurrency(
                      invoice.total_net,
                      invoice.currency,
                    )}
                  </dd>
                </div>

                <div>
                  <dt>{t('invoiceDetail.totals.vat')}</dt>
                  <dd>
                    {formatCurrency(
                      invoice.vat_amount,
                      invoice.currency,
                    )}
                  </dd>
                </div>
              </>
            )}

            <div className="invoice-total-row">
              <dt>{t('invoiceDetail.totals.total')}</dt>
              <dd>
                {formatCurrency(
                  invoice.total_gross,
                  invoice.currency,
                )}
              </dd>
            </div>
          </dl>

          {invoice.vat_exempt && invoice.vat_exemption_note && (
            <p className="muted">{invoice.vat_exemption_note}</p>
          )}
        </article>
      </section>

      {isAdmin &&
        invoice.status === 'draft' &&
        invoice.document_type === 'invoice' && (
          <InvoiceFinalizeForm
            invoiceId={invoice.id}
            onFinalized={handleFinalized}
            canNotifyCustomer={canSendInvoiceEmail}
            notifyByDefault={invoice.review_status !== null}
          />
      )}

      {isAdmin &&
        invoice.status === 'draft' &&
        invoice.document_type ===
          'cancellation' && (
          <InvoiceCancellationFinalizeForm
            cancellationId={invoice.id}
            onFinalized={handleFinalized}
          />
      )}

      {invoice.document_type === 'invoice' &&
        invoice.cancellation_invoice_id !== null && (
        <section
          className={[
            'card detail-section billing-start-notice',
            invoice.cancellation_status === 'finalized'
              ? 'billing-start-notice-warning'
              : '',
          ]
            .filter(Boolean)
            .join(' ')}
          role="note"
        >
          <strong>
            {invoice.cancellation_status === 'finalized'
              ? t('invoiceDetail.cancelledBy')
              : t('invoiceDetail.cancellationDraftBy')}{' '}
            <Link to={`/invoices/${invoice.cancellation_invoice_id}`}>
              {invoice.cancellation_invoice_number ??
                t('common.draftNumber', {
                  id: invoice.cancellation_invoice_id,
                })}
            </Link>
          </strong>
        </section>
      )}

      {invoice.document_type ===
        'cancellation' && (
        <section className="card detail-section">
          <p className="eyebrow">
            {t('invoiceDetail.cancellation.eyebrow')}
          </p>

          <dl className="detail-list">
            <div>
              <dt>{t('invoiceDetail.cancellation.original')}</dt>
              <dd>
                {invoice.original_invoice_id ? (
                  <Link to={`/invoices/${invoice.original_invoice_id}`}>
                    {invoice.original_invoice_number ??
                      `#${invoice.original_invoice_id}`}
                  </Link>
                ) : (
                  '–'
                )}
              </dd>
            </div>

            <div>
              <dt>{t('invoiceDetail.cancellation.reason')}</dt>
              <dd>
                {invoice.cancellation_reason ??
                  '–'}
              </dd>
            </div>
          </dl>
        </section>
      )}

      <section className="card table-card detail-section">
        <div className="section-heading">
          <div>
            <p className="eyebrow">
              {t('invoiceDetail.items.eyebrow')}
            </p>

            <h2>
              {t('invoiceDetail.items.count', {
                count: invoice.items.length,
              })}
            </h2>
          </div>
        </div>

        <div className="table-scroll">
          <table className="data-table invoice-items-table">
            <thead>
              <tr>
                <th>{t('invoiceDetail.items.position')}</th>
                <th className="invoice-item-description">
                  {t('invoiceDetail.items.description')}
                </th>
                <th>{t('invoiceDetail.items.period')}</th>
                <th>{t('invoiceDetail.items.station')}</th>
                <th className="table-number">
                  {t('invoiceDetail.items.energy')}
                </th>
                {!invoice.vat_exempt && (
                  <>
                    <th className="table-number">
                      {t('invoiceDetail.items.net')}
                    </th>
                    <th className="table-number">
                      {t('invoiceDetail.items.vat')}
                    </th>
                  </>
                )}
                <th className="table-number">
                  {invoice.vat_exempt
                    ? t('invoiceDetail.items.amount')
                    : t('invoiceDetail.items.gross')}
                </th>
              </tr>
            </thead>

            <tbody>
              {invoice.items.map((item) => (
                <tr key={item.id}>
                  <td>
                    {item.position_number}
                  </td>

                  <td className="invoice-item-description">
                    <strong>
                      {item.description}
                    </strong>
                  </td>

                  <td>
                    {item.item_type ===
                    'charging_session' ? (
                      <>
                        {formatLocalDateTime(
                          item.session_start,
                        )}
                        <br />
                        <span className="muted">
                          {t('common.until')}{' '}
                          {formatLocalDateTime(
                            item.session_end,
                          )}
                        </span>
                      </>
                    ) : (
                      '–'
                    )}
                  </td>

                  <td>{item.station_id ?? '–'}</td>

                  <td className="table-number">
                    {item.energy_total_kwh === null
                      ? '–'
                      : `${formatNumber(
                          item.energy_total_kwh,
                        )} kWh`}
                  </td>

                  {!invoice.vat_exempt && (
                    <>
                      <td className="table-number">
                        {formatCurrency(
                          item.net_amount,
                          invoice.currency,
                        )}
                      </td>

                      <td className="table-number">
                        {formatCurrency(
                          item.vat_amount,
                          invoice.currency,
                        )}
                      </td>
                    </>
                  )}

                  <td className="table-number">
                    <strong>
                      {formatCurrency(
                        item.gross_amount,
                        invoice.currency,
                      )}
                    </strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {isAdmin &&
        invoice.status === 'finalized' &&
        invoice.document_type === 'invoice' &&
        invoice.cancelled_at === null &&
        invoice.user_id !== null && (
          <InvoiceCancellationCreateForm
            invoiceId={invoice.id}
          />
      )}
    </div>
  )
}

export default InvoiceDetailPage
