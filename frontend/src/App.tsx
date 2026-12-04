import { useDeferredValue, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { createDevice, listDevices } from './api'
import type { Device, DeviceCreate, DeviceStatus, DeviceType } from './api'
import './dashboard.css'

type Filters = {
  search: string
  status: DeviceStatus | 'all'
  deviceType: DeviceType | 'all'
}

function makeDeviceId(): string {
  return crypto.randomUUID()
}

function emptyDevice(): DeviceCreate {
  return { device_id: makeDeviceId(), name: '', device_type: 'router', ip_address: '' }
}

function isValidIPv4(address: string): boolean {
  const octets = address.split('.')
  return octets.length === 4 && octets.every((octet) => {
    if (!/^(0|[1-9]\d{0,2})$/.test(octet)) return false
    return Number(octet) <= 255
  })
}

function App() {
  const [inventory, setInventory] = useState<Device[]>([])
  const [devices, setDevices] = useState<Device[]>([])
  const [filters, setFilters] = useState<Filters>({ search: '', status: 'all', deviceType: 'all' })
  const deferredSearch = useDeferredValue(filters.search.trim())
  const [refreshKey, setRefreshKey] = useState(0)
  const queryKey = JSON.stringify([deferredSearch, filters.status, filters.deviceType, refreshKey])
  const [loadedQuery, setLoadedQuery] = useState('')
  const loading = loadedQuery !== queryKey
  const [error, setError] = useState('')
  const [formOpen, setFormOpen] = useState(false)
  const [form, setForm] = useState<DeviceCreate>(emptyDevice)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true

    const query = { search: deferredSearch, status: filters.status, deviceType: filters.deviceType }
    const filtered = Boolean(query.search) || query.status !== 'all' || query.deviceType !== 'all'

    Promise.all([listDevices(), filtered ? listDevices(query) : listDevices()])
      .then(([allDevices, visibleDevices]) => {
        if (!active) return
        setInventory(allDevices)
        setDevices(visibleDevices)
        setError('')
        setLoadedQuery(queryKey)
      })
      .catch((cause: unknown) => {
        if (!active) return
        setError(cause instanceof Error ? cause.message : 'Unable to load devices.')
        setLoadedQuery(queryKey)
      })

    return () => { active = false }
  }, [deferredSearch, filters.status, filters.deviceType, refreshKey, queryKey])

  const onlineCount = inventory.filter((device) => device.status === 'online').length
  const offlineCount = inventory.length - onlineCount
  const filtersActive = Boolean(filters.search || filters.status !== 'all' || filters.deviceType !== 'all')

  function clearFilters() {
    setFilters({ search: '', status: 'all', deviceType: 'all' })
  }

  function openForm() {
    setForm(emptyDevice())
    setFormError('')
    setFormOpen(true)
  }

  async function submitDevice(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError('')
    if (!form.name.trim()) return setFormError('Enter a device name.')
    if (!isValidIPv4(form.ip_address)) return setFormError('Enter a valid IPv4 address.')

    setSaving(true)
    try {
      await createDevice({ ...form, name: form.name.trim() })
      setFormOpen(false)
      setNotice(`${form.name.trim()} was registered.`)
      clearFilters()
      setRefreshKey((key) => key + 1)
    } catch (cause) {
      setFormError(cause instanceof Error ? cause.message : 'Unable to register this device.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top" aria-label="NetPulse home">
          <span className="brand-mark" aria-hidden="true">N</span>
          <span><strong>NetPulse</strong><small>NETWORK OPERATIONS</small></span>
        </a>
        <div className="connection"><span className="connection-dot" />API CONNECTED</div>
      </header>

      <main id="top" className="dashboard">
        <section className="page-heading">
          <div>
            <p className="eyebrow">INVENTORY / DEVICES</p>
            <h1>Device management</h1>
            <p className="subheading">Monitor and register network equipment.</p>
          </div>
          <button className="primary-button" onClick={openForm} type="button"><span aria-hidden="true">+</span> Add Device</button>
        </section>

        {notice && <div className="notice" role="status">{notice}<button type="button" onClick={() => setNotice('')} aria-label="Dismiss message">×</button></div>}
        {error && <div className="error-banner" role="alert">{error}</div>}

        <section className="summary-grid" aria-label="Device totals">
          <article className="summary-item summary-total"><span className="summary-label">Total devices</span><strong>{inventory.length}</strong><span className="summary-mark">ALL</span></article>
          <article className="summary-item summary-online"><span className="summary-label">Online</span><strong>{onlineCount}</strong><span className="summary-mark">LIVE</span></article>
          <article className="summary-item summary-offline"><span className="summary-label">Offline</span><strong>{offlineCount}</strong><span className="summary-mark">CHECK</span></article>
        </section>

        <section className="inventory-section" aria-labelledby="inventory-title">
          <div className="section-heading">
            <div><p className="eyebrow">FLEET OVERVIEW</p><h2 id="inventory-title">Device inventory</h2></div>
            <span className="result-count">{loading ? 'Updating…' : `${devices.length} shown`}</span>
          </div>
          <div className="filters" aria-label="Device filters">
            <label className="search-field"><span>Search by name</span><input type="search" value={filters.search} onChange={(event) => setFilters((current) => ({ ...current, search: event.target.value }))} placeholder="e.g. Cisco" /></label>
            <label><span>Status</span><select value={filters.status} onChange={(event) => setFilters((current) => ({ ...current, status: event.target.value as Filters['status'] }))}><option value="all">All statuses</option><option value="online">Online</option><option value="offline">Offline</option></select></label>
            <label><span>Device type</span><select value={filters.deviceType} onChange={(event) => setFilters((current) => ({ ...current, deviceType: event.target.value as Filters['deviceType'] }))}><option value="all">All types</option><option value="router">Router</option><option value="switch">Switch</option><option value="server">Server</option></select></label>
            <button className="clear-button" disabled={!filtersActive} onClick={clearFilters} type="button">Clear filters</button>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Device ID</th><th>Name</th><th>Type</th><th>IP address</th><th>Status</th></tr></thead>
              <tbody>
                {loading ? <tr><td className="table-message" colSpan={5}>Loading inventory…</td></tr>
                  : error ? <tr><td className="table-message" colSpan={5}>Inventory could not be loaded.</td></tr>
                    : devices.length === 0 ? <tr><td className="table-message" colSpan={5}>{filtersActive ? 'No devices match these filters.' : 'No devices registered yet.'}</td></tr>
                      : devices.map((device) => <tr key={device.device_id}>
                        <td className="device-id">{device.device_id}</td><td className="device-name">{device.name}</td>
                        <td><span className={`type-label type-${device.device_type}`}>{device.device_type}</span></td>
                        <td className="ip-address">{device.ip_address}</td>
                        <td><span className={`status-label status-${device.status}`}><span />{device.status}</span></td>
                      </tr>)}
              </tbody>
            </table>
          </div>
          <div className="table-foot"><span>Sorted by device ID</span><span>{inventory.length} devices in fleet</span></div>
        </section>
      </main>

      {formOpen && <div className="dialog-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) setFormOpen(false) }}>
        <section aria-labelledby="form-title" aria-modal="true" className="device-dialog" role="dialog">
          <div className="dialog-heading"><div><p className="eyebrow">INVENTORY / NEW RECORD</p><h2 id="form-title">Add device</h2></div><button className="close-button" type="button" onClick={() => setFormOpen(false)} aria-label="Close form" disabled={saving}>×</button></div>
          <p className="dialog-copy">Register equipment in the NetPulse inventory.</p>
          <form onSubmit={submitDevice}>
            <label className="form-field"><span>Device ID <em>UUID</em></span><input value={form.device_id} readOnly aria-readonly="true" /></label>
            <label className="form-field"><span>Device name <b>*</b></span><input required maxLength={100} value={form.name} onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))} placeholder="Chennai-Edge-Router" autoFocus /></label>
            <label className="form-field"><span>Device type <b>*</b></span><select required value={form.device_type} onChange={(event) => setForm((current) => ({ ...current, device_type: event.target.value as DeviceType }))}><option value="router">Router</option><option value="switch">Switch</option><option value="server">Server</option></select></label>
            <label className="form-field"><span>IPv4 address <b>*</b></span><input required inputMode="decimal" value={form.ip_address} onChange={(event) => setForm((current) => ({ ...current, ip_address: event.target.value }))} placeholder="192.168.80.10" /></label>
            {formError && <p className="form-error" role="alert">{formError}</p>}
            <div className="form-actions"><button className="secondary-button" type="button" disabled={saving} onClick={() => setFormOpen(false)}>Cancel</button><button className="primary-button" type="submit" disabled={saving}>{saving ? 'Registering…' : 'Register device'}</button></div>
          </form>
        </section>
      </div>}
    </div>
  )
}

export default App
