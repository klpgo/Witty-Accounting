import {
  type FormEvent,
  useEffect,
  useState,
} from 'react'
import {
  Link,
  useNavigate,
} from 'react-router-dom'

import {
  checkInvoiceDraft,
  createInvoiceDraft,
  InvoiceApiError,
  type InvoiceDraftCheck,
  type InvoiceDraftCheckRun,
} from '../api/invoices'
import {
  getGlobalSettings,
  SettingsApiError,
} from '../api/settings'
import {
  listUsers,
  UserApiError,
  type User,
} from '../api/users'
import { getAccessToken } from '../auth/tokenStorage'
import { useAuth } from '../auth/useAuth'
import {
  formatDate,
  formatLocalDateTime,
  formatServicePeriod,
} from '../utils/dateFormat'
import { useTranslation } from '../i18n/useTranslation'
import SystemMessage from '../components/SystemMessage'

function padNumber(value: number): string {
  return String(value).padStart(2, '0')
}

function formatDateTimeLocal(
  date: Date,
): string {
  return [
    date.getFullYear(),
    '-',
    padNumber(date.getMonth() + 1),
    '-',
    padNumber(date.getDate()),
    'T',
    padNumber(date.getHours()),
    ':',
    padNumber(date.getMinutes()),
  ].join('')
}

// Vorbelegt ist der abgeschlossene Vormonat: abgerechnet wird in der Regel
// nach Monatsende (z. B. am 08.12. für November). Das Ende ist exklusiv,
// 01.11. 00:00 bis 01.12. 00:00 erscheint als "01.11.2026 – 30.11.2026".
// new Date() rechnet den Jahreswechsel selbst (Januar → Dezember Vorjahr).
function getDefaultPeriodStart(): string {
  const now = new Date()

  return formatDateTimeLocal(
    new Date(
      now.getFullYear(),
      now.getMonth() - 1,
      1,
      0,
      0,
    ),
  )
}

function getDefaultPeriodEnd(): string {
  const now = new Date()

  return formatDateTimeLocal(
    new Date(
      now.getFullYear(),
      now.getMonth(),
      1,
      0,
      0,
    ),
  )
}

// "2026-10-01T00:00:00" → Wert für <input type="datetime-local">
function toDateTimeLocalValue(value: string): string {
  return value.slice(0, 16)
}

function hasCheckWarnings(check: InvoiceDraftCheck | null): boolean {
  return (
    check !== null &&
    (check.period_end_in_future ||
      check.earlier_sessions > 0 ||
      check.existing_draft_id !== null ||
      check.overlapping_runs.length > 0)
  )
}

function getUserLabel(user: User): string {
  const fullName = [
    user.first_name,
    user.last_name,
  ]
    .filter(Boolean)
    .join(' ')

  return `${fullName} – ${user.email}`
}


function InvoiceDraftCreatePage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { signOut } = useAuth()

  const [users, setUsers] =
    useState<User[]>([])

  const [selectedUserId, setSelectedUserId] =
    useState('')

  const [
    servicePeriodStart,
    setServicePeriodStart,
  ] = useState(getDefaultPeriodStart)

  const [
    servicePeriodEnd,
    setServicePeriodEnd,
  ] = useState(getDefaultPeriodEnd)

  // Grundgebühr anteilig für die Tage im Zeitraum (z. B. für eine Woche)
  const [prorateBaseFee, setProrateBaseFee] =
    useState(false)

  const [isLoadingUsers, setIsLoadingUsers] =
    useState(true)

  const [isSubmitting, setIsSubmitting] =
    useState(false)

  const [billingStartDate, setBillingStartDate] =
    useState<string | null>(null)

  const [
    errorMessage,
    setErrorMessage,
  ] = useState<string | null>(null)

  // Hinweise zum Zeitraum (Prüfung im Backend)
  const [periodCheck, setPeriodCheck] =
    useState<InvoiceDraftCheck | null>(null)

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

    async function loadFormData(): Promise<void> {
      try {
        const [loadedUsers, globalSettings] =
          await Promise.all([
            listUsers(
              token,
              controller.signal,
            ),
            getGlobalSettings(
              token,
              controller.signal,
            ),
          ])

        const activeUsers = loadedUsers.filter(
          (user) => user.active,
        )

        setUsers(activeUsers)

        if (activeUsers.length > 0) {
          setSelectedUserId(
            String(activeUsers[0].id),
          )
        }

        setBillingStartDate(
          globalSettings.billing_start_date,
        )
      } catch (error) {
        if (
          error instanceof Error &&
          error.name === 'AbortError'
        ) {
          return
        }

        if (
          (error instanceof UserApiError ||
            error instanceof SettingsApiError) &&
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
            : t('draft.usersLoadFailed'),
        )
      } finally {
        if (!controller.signal.aborted) {
          setIsLoadingUsers(false)
        }
      }
    }

    void loadFormData()

    return () => {
      controller.abort()
    }
  }, [navigate, signOut])

  useEffect(() => {
    const userId = Number(selectedUserId)

    if (
      !Number.isInteger(userId) ||
      userId <= 0 ||
      servicePeriodStart === '' ||
      servicePeriodEnd === '' ||
      servicePeriodStart >= servicePeriodEnd
    ) {
      setPeriodCheck(null)
      return
    }

    const accessToken = getAccessToken()

    if (accessToken === null) {
      return
    }

    const controller = new AbortController()

    // erst prüfen, wenn die Eingabe kurz ruht
    const timer = window.setTimeout(() => {
      checkInvoiceDraft(
        accessToken,
        {
          user_id: userId,
          service_period_start: servicePeriodStart,
          service_period_end: servicePeriodEnd,
        },
        controller.signal,
      )
        .then(setPeriodCheck)
        .catch(() => {
          // Hinweise sind optional; Fehler zeigt spätestens das Anlegen
          if (!controller.signal.aborted) {
            setPeriodCheck(null)
          }
        })
    }, 400)

    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [selectedUserId, servicePeriodStart, servicePeriodEnd])

  function applyRunPeriod(run: InvoiceDraftCheckRun): void {
    setServicePeriodStart(toDateTimeLocalValue(run.period_start))
    setServicePeriodEnd(toDateTimeLocalValue(run.period_end))
    // die automatische Abrechnung berechnet die Grundgebühr anteilig
    setProrateBaseFee(true)
  }

  const billingStartDateTime =
    billingStartDate === null
      ? null
      : `${billingStartDate}T00:00`

  const periodIsBeforeBillingStart =
    billingStartDateTime !== null &&
    servicePeriodEnd <= billingStartDateTime

  const periodStartsBeforeBillingStart =
    billingStartDateTime !== null &&
    servicePeriodStart < billingStartDateTime &&
    servicePeriodEnd > billingStartDateTime

  async function handleSubmit(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault()

    const userId = Number(selectedUserId)

    if (
      !Number.isInteger(userId) ||
      userId <= 0
    ) {
      setErrorMessage(
        t('draft.userMissing'),
      )
      return
    }

    if (
      servicePeriodStart >= servicePeriodEnd
    ) {
      setErrorMessage(
        t('draft.endBeforeStart'),
      )
      return
    }

    if (periodIsBeforeBillingStart) {
      setErrorMessage(
        t('draft.beforeBillingStart'),
      )
      return
    }

    if (
      hasCheckWarnings(periodCheck) &&
      !window.confirm(t('draft.check.confirm'))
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

    setErrorMessage(null)
    setIsSubmitting(true)

    try {
      const invoice = await createInvoiceDraft(
        accessToken,
        {
          user_id: userId,
          service_period_start:
            servicePeriodStart,
          service_period_end:
            servicePeriodEnd,
          prorate_base_fee: prorateBaseFee,
        },
      )

      navigate(
        `/invoices/${invoice.id}`,
        {
          replace: true,
        },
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

      setErrorMessage(
        error instanceof Error
          ? error.message
          : t('draft.failed'),
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="page invoice-create-page">
      <Link
        className="back-link"
        to="/invoices"
      >
        {t('invoiceDetail.back')}
      </Link>

      <header className="page-header create-page-header">
        <div>
          <p className="eyebrow">
            {t('invoices.eyebrow')}
          </p>

          <h1>{t('draft.title')}</h1>

          <p className="muted">
            {t('draft.intro')}
          </p>
        </div>
      </header>

      <section className="card create-form-card">
        {isLoadingUsers ? (
          <p className="muted">
            {t('draft.loadingUsers')}
          </p>
        ) : (
          <form
            className="invoice-create-form"
            onSubmit={handleSubmit}
          >
            <label className="form-field">
              <span>{t('draft.user')}</span>

              <select
                value={selectedUserId}
                onChange={(event) => {
                  setSelectedUserId(
                    event.target.value,
                  )
                }}
                disabled={
                  users.length === 0 ||
                  isSubmitting
                }
                required
              >
                {users.length === 0 && (
                  <option value="">
                    {t('draft.noActiveUsers')}
                  </option>
                )}

                {users.map((user) => (
                  <option
                    key={user.id}
                    value={user.id}
                  >
                    {getUserLabel(user)}
                  </option>
                ))}
              </select>
            </label>

            <div className="form-grid">
              <label className="form-field">
                <span>
                  {t('draft.periodFrom')}
                </span>

                <input
                  type="datetime-local"
                  value={servicePeriodStart}
                  onChange={(event) => {
                    setServicePeriodStart(
                      event.target.value,
                    )
                  }}
                  disabled={isSubmitting}
                  required
                />
              </label>

              <label className="form-field">
                <span>
                  {t('draft.periodTo')}
                </span>

                <input
                  type="datetime-local"
                  value={servicePeriodEnd}
                  onChange={(event) => {
                    setServicePeriodEnd(
                      event.target.value,
                    )
                  }}
                  disabled={isSubmitting}
                  required
                />
              </label>
            </div>

            {billingStartDate !== null && (
              <div
                className={[
                  'billing-start-notice',
                  periodIsBeforeBillingStart ||
                  periodStartsBeforeBillingStart
                    ? 'billing-start-notice-warning'
                    : '',
                ]
                  .filter(Boolean)
                  .join(' ')}
                role={
                  periodIsBeforeBillingStart
                    ? 'alert'
                    : 'note'
                }
              >
                <strong>
                  {t('draft.billingStart', {
                    date: formatDate(billingStartDate),
                  })}
                </strong>

                <span>
                  {' '}
                  {periodIsBeforeBillingStart
                    ? t('draft.billingStart.before')
                    : periodStartsBeforeBillingStart
                      ? t('draft.billingStart.startsBefore')
                      : t('draft.billingStart.info')}
                </span>

                {periodIsBeforeBillingStart && (
                  <Link to="/admin/settings">
                    {t('draft.billingStart.change')}
                  </Link>
                )}
              </div>
            )}

            {periodCheck !== null &&
              hasCheckWarnings(periodCheck) && (
              <div
                className="billing-start-notice billing-start-notice-warning"
                role="note"
              >
                <strong>{t('draft.check.title')}</strong>

                <ul className="draft-check-list">
                  {periodCheck.period_end_in_future && (
                    <li>{t('draft.check.periodOpen')}</li>
                  )}

                  {periodCheck.earlier_sessions > 0 && (
                    <li>
                      {t('draft.check.earlierSessions', {
                        count: periodCheck.earlier_sessions,
                        date: formatLocalDateTime(
                          periodCheck.earliest_earlier_session_end,
                        ),
                      })}
                    </li>
                  )}

                  {periodCheck.existing_draft_id !== null && (
                    <li>
                      {t('draft.check.existingDraft')}{' '}
                      <Link
                        to={`/invoices/${periodCheck.existing_draft_id}`}
                      >
                        {t('draft.check.openDraft', {
                          id: periodCheck.existing_draft_id,
                        })}
                      </Link>
                    </li>
                  )}

                  {periodCheck.overlapping_runs.map((run) => (
                    <li key={run.id}>
                      {t(
                        run.same_period
                          ? 'draft.check.runSamePeriod'
                          : 'draft.check.runOverlap',
                        {
                          period: formatServicePeriod(
                            run.period_start,
                            run.period_end,
                          ),
                        },
                      )}

                      {!run.same_period && (
                        <button
                          className="button button-secondary draft-check-apply"
                          type="button"
                          disabled={isSubmitting}
                          onClick={() => {
                            applyRunPeriod(run)
                          }}
                        >
                          {t('draft.check.applyRunPeriod')}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <label className="settings-checkbox-control">
              <input
                type="checkbox"
                checked={prorateBaseFee}
                disabled={isSubmitting}
                onChange={(event) => {
                  setProrateBaseFee(event.target.checked)
                }}
              />
              <span>
                {t('draft.prorateBaseFee')}
                <br />
                <small className="muted">
                  {t('draft.prorateBaseFeeHint')}
                </small>
              </span>
            </label>

            <SystemMessage
        kind="error"
        message={errorMessage}
        onClose={() => {
          setErrorMessage(null)
        }}
      />

            <div className="form-actions">
              <Link
                className="button button-secondary"
                to="/invoices"
              >
                Abbrechen
              </Link>

              <button
                className="button button-primary"
                type="submit"
                disabled={
                  isSubmitting ||
                  users.length === 0 ||
                  periodIsBeforeBillingStart
                }
              >
                {isSubmitting
                  ? t('draft.submitting')
                  : t('draft.submit')}
              </button>
            </div>
          </form>
        )}
      </section>
    </div>
  )
}

export default InvoiceDraftCreatePage
