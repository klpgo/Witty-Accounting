import {
  type FormEvent,
  useCallback,
  useEffect,
  useState,
} from 'react'
import { useNavigate } from 'react-router-dom'

import {
  getGlobalSettings,
  SettingsApiError,
  updateGlobalSettings,
  type GlobalSettings,
} from '../api/settings'
import { getAccessToken } from '../auth/tokenStorage'
import { useAuth } from '../auth/useAuth'
import { useTranslation } from '../i18n/useTranslation'
import SystemMessage from '../components/SystemMessage'

// Mahnung (Zahlungserinnerung): Betreff und Text je Sprache der Rechnung

type ReminderLanguage = 'de' | 'en'

interface ReminderText {
  subject: string
  body: string
}

type ReminderTexts = Record<ReminderLanguage, ReminderText>

const LANGUAGES: ReminderLanguage[] = ['de', 'en']

const EMPTY_TEXTS: ReminderTexts = {
  de: { subject: '', body: '' },
  en: { subject: '', body: '' },
}

function textsFromSettings(
  settings: GlobalSettings,
): ReminderTexts {
  return {
    de: {
      subject: settings.reminder_subject_de,
      body: settings.reminder_body_de,
    },
    en: {
      subject: settings.reminder_subject_en,
      body: settings.reminder_body_en,
    },
  }
}

function AdminReminderSettingsForm() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { signOut } = useAuth()

  const [texts, setTexts] =
    useState<ReminderTexts>(EMPTY_TEXTS)

  const [isLoading, setIsLoading] =
    useState(true)
  const [isSaving, setIsSaving] =
    useState(false)

  const [
    errorMessage,
    setErrorMessage,
  ] = useState<string | null>(null)
  const [
    successMessage,
    setSuccessMessage,
  ] = useState<string | null>(null)

  const handleUnauthorized = useCallback((): void => {
    signOut()

    navigate('/login', {
      replace: true,
    })
  }, [navigate, signOut])

  useEffect(() => {
    const controller = new AbortController()

    async function loadSettings(): Promise<void> {
      const accessToken = getAccessToken()

      if (accessToken === null) {
        handleUnauthorized()
        return
      }

      setIsLoading(true)
      setErrorMessage(null)

      try {
        setTexts(
          textsFromSettings(
            await getGlobalSettings(
              accessToken,
              controller.signal,
            ),
          ),
        )
      } catch (error) {
        if (
          error instanceof DOMException &&
          error.name === 'AbortError'
        ) {
          return
        }

        if (
          error instanceof SettingsApiError &&
          error.status === 401
        ) {
          handleUnauthorized()
          return
        }

        setErrorMessage(
          error instanceof Error
            ? error.message
            : t('settings.reminder.loadFailed'),
        )
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false)
        }
      }
    }

    void loadSettings()

    return () => {
      controller.abort()
    }
  }, [handleUnauthorized])

  function updateText(
    language: ReminderLanguage,
    field: keyof ReminderText,
    value: string,
  ): void {
    setTexts((current) => ({
      ...current,
      [language]: {
        ...current[language],
        [field]: value,
      },
    }))
  }

  async function handleSubmit(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault()

    const accessToken = getAccessToken()

    if (accessToken === null) {
      handleUnauthorized()
      return
    }

    setIsSaving(true)
    setErrorMessage(null)
    setSuccessMessage(null)

    try {
      // leere Felder: Standardtext
      const updatedSettings =
        await updateGlobalSettings(
          accessToken,
          {
            reminder_subject_de:
              texts.de.subject.trim() || null,
            reminder_body_de:
              texts.de.body.trim() || null,
            reminder_subject_en:
              texts.en.subject.trim() || null,
            reminder_body_en:
              texts.en.body.trim() || null,
          },
        )

      setTexts(
        textsFromSettings(updatedSettings),
      )

      setSuccessMessage(
        t('settings.reminder.saved'),
      )
    } catch (error) {
      if (
        error instanceof SettingsApiError &&
        error.status === 401
      ) {
        handleUnauthorized()
        return
      }

      setErrorMessage(
        error instanceof Error
          ? error.message
          : t('settings.reminder.saveFailed'),
      )
    } finally {
      setIsSaving(false)
    }
  }

  if (isLoading) {
    return (
      <section className="card">
        <p className="muted">
          {t('settings.reminder.loading')}
        </p>
      </section>
    )
  }

  return (
    <form
      className="card settings-form"
      onSubmit={handleSubmit}
    >
      <section className="settings-section">
        <div>
          <h2>{t('settings.reminder.title')}</h2>

          <p className="muted">
            {t('settings.reminder.intro')}
          </p>

          <p className="form-hint">
            {t('settings.reminder.placeholders')}
          </p>
        </div>

        <SystemMessage
          kind="error"
          message={errorMessage}
          onClose={() => {
            setErrorMessage(null)
          }}
        />

        <SystemMessage
          kind="success"
          message={successMessage}
          onClose={() => {
            setSuccessMessage(null)
          }}
        />

        {LANGUAGES.map((language) => (
          <div
            key={language}
            className="settings-subsection"
          >
            <h3>
              {language === 'de'
                ? t('settings.reminder.language.de')
                : t('settings.reminder.language.en')}
            </h3>

            <label className="form-field">
              {t('settings.reminder.subject')}
              <input
                type="text"
                value={texts[language].subject}
                maxLength={255}
                onChange={(event) => {
                  updateText(
                    language,
                    'subject',
                    event.target.value,
                  )
                }}
              />
            </label>

            <label className="form-field">
              {t('settings.reminder.body')}
              <textarea
                value={texts[language].body}
                maxLength={10000}
                rows={14}
                onChange={(event) => {
                  updateText(
                    language,
                    'body',
                    event.target.value,
                  )
                }}
              />
            </label>

            <div className="settings-actions">
              <button
                className="button button-secondary"
                type="button"
                title={t('settings.reminder.resetHint')}
                onClick={() => {
                  updateText(language, 'subject', '')
                  updateText(language, 'body', '')
                }}
              >
                {t('settings.reminder.reset')}
              </button>
            </div>
          </div>
        ))}
      </section>

      <div className="settings-actions">
        <button
          className="button button-primary"
          type="submit"
          disabled={isSaving}
        >
          {isSaving
            ? t('settings.reminder.saving')
            : t('settings.reminder.save')}
        </button>
      </div>
    </form>
  )
}

export default AdminReminderSettingsForm
