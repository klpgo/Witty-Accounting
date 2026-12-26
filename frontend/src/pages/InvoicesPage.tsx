import {
  useEffect,
  useMemo,
  useState,
} from 'react'
import {
  Link,
  useNavigate,
} from 'react-router-dom'

import {
  InvoiceApiError,
  getInvoiceRange,
  listInvoices,
  type Invoice,
} from '../api/invoices'
import { getAccessToken } from '../auth/tokenStorage'
import { useAuth } from '../auth/useAuth'
import {
  formatDate,
  formatUtcDateTime,
} from '../utils/dateFormat'
import {
  formatCurrency,
} from '../utils/numberFormat'
import {
  documentTypeLabel,
  invoiceBadge,
} from '../i18n/invoiceLabels'
import { useTranslation } from '../i18n/useTranslation'
import TimeWindowControl, {
  monthStartBefore,
} from '../components/TimeWindowControl'


function InvoicesPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { user, signOut } = useAuth()
  const isAdmin = user?.is_admin === true

  const [invoices, setInvoices] =
    useState<Invoice[]>([])

  // Angezeigter Zeitraum: Rechnungen der letzten zwölf Monate,
  // Entwürfe immer
  const defaultSince = useMemo(() => monthStartBefore(11), [])
  const [since, setSince] = useState<string | null>(defaultSince)
  const [oldestIssueDate, setOldestIssueDate] =
    useState<string | null>(null)

  const [isLoading, setIsLoading] =
    useState(true)

  const [
    errorMessage,
    setErrorMessage,
  ] = useState<string | null>(null)

  useEffect(() => {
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

    async function loadInvoices(): Promise<void> {
      try {
        const [loadedInvoices, loadedOldest] = await Promise.all([
          listInvoices(token, controller.signal, since),
          getInvoiceRange(token, controller.signal),
        ])

        setInvoices(loadedInvoices)
        setOldestIssueDate(loadedOldest)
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
            : t('invoices.loadFailed'),
        )
      } finally {
        setIsLoading(false)
      }
    }

    void loadInvoices()

    return () => {
      controller.abort()
    }
  }, [navigate, signOut, since])

  return (
    <div className="page invoices-page">
      <header className="page-header">
        <div>
          <p className="eyebrow">
            {t('invoices.eyebrow')}
          </p>

          <h1>{t('invoices.title')}</h1>

          <p className="muted">
            {isAdmin
              ? t('invoices.intro.admin')
              : t('invoices.intro.user')}
          </p>
        </div>
        {isAdmin && (
          <Link
            className="button button-primary"
            to="/invoices/new"
          >
            {t('invoices.createDraft')}
          </Link>
        )}
      </header>

      {isLoading && (
        <section className="card">
          <p className="muted">
            {t('invoices.loading')}
          </p>
        </section>
      )}

      {!isLoading && errorMessage && (
        <section
          className="card form-error"
          role="alert"
        >
          {errorMessage}
        </section>
      )}

      {!isLoading &&
        !errorMessage &&
        invoices.length === 0 && (
          <section className="card">
            <h2>{t('invoices.empty.title')}</h2>

            <p className="muted">
              {isAdmin
                ? t('invoices.empty.admin')
                : t('invoices.empty.user')}
            </p>
          </section>
        )}

      {!isLoading &&
        !errorMessage &&
        invoices.length > 0 && (
          <section className="card table-card">
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>{t('invoices.col.number')}</th>
                    <th>{t('invoices.col.type')}</th>
                    <th>{t('invoices.col.recipient')}</th>
                    <th>{t('invoices.col.status')}</th>
                    <th>{t('invoices.col.issueDate')}</th>
                    <th>{t('invoices.col.due')}</th>
                    <th className="table-number">
                      {t('invoices.col.total')}
                    </th>
                  </tr>
                </thead>

                <tbody>
                  {invoices.map((invoice) => {
                    const isCancelled =
                      invoice.cancellation_status === 'finalized'

                    return (
                    <tr
                      key={invoice.id}
                      className={
                        isCancelled ? 'invoice-row-cancelled' : undefined
                      }
                    >
                      <td>
                        <Link
                          className="table-link"
                          to={`/invoices/${invoice.id}`}
                        >
                          {invoice.invoice_number ??
                            t('common.draftNumber', {
                              id: invoice.id,
                            })}
                        </Link>

                        {invoice.document_type === 'cancellation' &&
                          invoice.original_invoice_id !== null && (
                          <span className="invoice-link-note">
                            {t('invoices.cancellationOf')}{' '}
                            <Link
                              to={`/invoices/${invoice.original_invoice_id}`}
                            >
                              {invoice.original_invoice_number ??
                                t('common.draftNumber', {
                                  id: invoice.original_invoice_id,
                                })}
                            </Link>
                          </span>
                        )}

                        {invoice.cancellation_invoice_id !== null && (
                          <span className="invoice-link-note">
                            {t(
                              isCancelled
                                ? 'invoices.cancelledBy'
                                : 'invoices.cancellationDraftBy',
                            )}{' '}
                            <Link
                              to={`/invoices/${invoice.cancellation_invoice_id}`}
                            >
                              {invoice.cancellation_invoice_number ??
                                t('common.draftNumber', {
                                  id: invoice.cancellation_invoice_id,
                                })}
                            </Link>
                          </span>
                        )}
                      </td>

                      <td>
                        {documentTypeLabel(
                          t,
                          invoice.document_type,
                          true,
                        )}
                      </td>

                      <td>
                        {invoice.recipient_name}
                      </td>

                      <td>
                        <span
                          className={
                            invoiceBadge(t, invoice).className
                          }
                        >
                          {invoiceBadge(t, invoice).label}
                        </span>
                      </td>

                      <td>
                        {formatDate(
                          invoice.issue_date,
                        )}
                      </td>

                      <td>
                        {formatDate(
                          invoice.due_date,
                        )}
                        {invoice.reminder_count > 0 && (
                          <span
                            className="muted invoice-reminder-note"
                            title={t('invoices.remindedHint', {
                              date: formatUtcDateTime(
                                invoice.last_reminder_at,
                              ),
                            })}
                          >
                            {t('invoices.reminded', {
                              count: invoice.reminder_count,
                            })}
                          </span>
                        )}
                      </td>

                      <td
                        className={
                          isCancelled
                            ? 'table-number invoice-amount-cancelled'
                            : 'table-number'
                        }
                      >
                        {formatCurrency(
                          invoice.total_gross,
                          invoice.currency,
                        )}
                      </td>
                    </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

      {!isLoading && !errorMessage && (
        <section className="card">
          <TimeWindowControl
            since={since}
            defaultSince={defaultSince}
            oldest={oldestIssueDate}
            stepMonths={12}
            defaultLabel={t('timeWindow.lastMonths', { count: 12 })}
            alwaysShownHint={t('invoices.timeWindowHint')}
            onChange={setSince}
          />
        </section>
      )}
    </div>
  )
}

export default InvoicesPage
