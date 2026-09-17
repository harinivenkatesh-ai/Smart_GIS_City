import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Badge, Card, ErrorState, LoadingState } from '../components/common'
import SpatialCanvas from '../components/canvas/SpatialCanvas'
import QueryControls from '../components/explorer/QueryControls'
import ResultsPanel from '../components/explorer/ResultsPanel'
import MetricsPanel from '../components/explorer/MetricsPanel'
import TracePanel from '../components/explorer/TracePanel'
import TracePlayer from '../components/explorer/TracePlayer'
import TreeLayerControls from '../components/explorer/TreeLayerControls'
import NodeInspector from '../components/explorer/NodeInspector'
import StructureNotes from '../components/explorer/StructureNotes'
import LayerPanel from '../components/explorer/LayerPanel'
import DynamicInsert from '../components/explorer/DynamicInsert'
import { indexCategories, useDataset } from '../hooks/useDataset'
import { useTreeStructures } from '../hooks/useTreeStructures'
import { deriveProjection, projectionErrorMetres, toLatLon } from '../lib/projection'
import { isWithinServiceArea, outOfAreaError } from '../lib/bounds'
import { searchNearest, searchPoint, searchRange, searchRoute } from '../api/endpoints'
import { ApiError } from '../api/client'

/**
 * Explorer — the main GIS screen.
 *
 * This component owns QUERY STATE and VIEW STATE ONLY.  It never decides which
 * POIs match a query, never computes a distance, never subdivides a region and
 * never groups objects into an MBR — the backend owns all of that, and the tree
 * geometry it draws is the backend's own serialised tree.
 */
export default function Explorer() {
  const { pois, categories, loading, error, refresh, addLocalPoi } = useDataset()
  const {
    quadtree,
    rtree,
    loading: treeLoading,
    error: treeError,
    load: loadTree,
    refresh: refreshTrees,
  } = useTreeStructures()
  const canvasRef = useRef(null)

  /* --------------------------- query inputs ---------------------------- */
  const [mode, setMode] = useState('nearest')
  const [index, setIndex] = useState('quadtree')
  const [category, setCategory] = useState('')
  const [k, setK] = useState(5)
  const [radiusKm, setRadiusKm] = useState(1)
  const [bufferKm, setBufferKm] = useState(1)
  const [withTrace, setWithTrace] = useState(true)

  const [queryPoint, setQueryPoint] = useState(null)
  const [rangeBox, setRangeBox] = useState(null)
  const [route, setRoute] = useState([])

  /* ------------------------------ results ------------------------------ */
  const [result, setResult] = useState(null)
  const [running, setRunning] = useState(false)
  const [queryError, setQueryError] = useState(null)
  const [lastRunSignature, setLastRunSignature] = useState(null)

  /* --------------------------- display state --------------------------- */
  const [visible, setVisible] = useState(() => new Set())
  const [showTrees, setShowTrees] = useState('none')
  const [quadDepth, setQuadDepth] = useState(3)
  const [rtreeDepth, setRtreeDepth] = useState(4)
  const [showLabels, setShowLabels] = useState(false)
  const [showCounts, setShowCounts] = useState(false)
  const [hoveredNode, setHoveredNode] = useState(null)
  const [selectedNode, setSelectedNode] = useState(null)
  const [playback, setPlayback] = useState({ index: -1, sequence: null })
  const [selectedId, setSelectedId] = useState(null)

  const categoryMap = useMemo(() => indexCategories(categories), [categories])
  const projection = useMemo(() => deriveProjection(pois), [pois])

  useEffect(() => {
    if (categories.length) setVisible(new Set(categories.map((c) => c.key)))
  }, [categories])

  useEffect(() => {
    if (!queryPoint && projection) {
      setQueryPoint({ latitude: 13.0827, longitude: 80.2707, x_km: 0, y_km: 0 })
    }
  }, [projection, queryPoint])

  const projectionError = useMemo(() => projectionErrorMetres(projection, pois), [projection, pois])

  /* --------------------- tree geometry (lazy load) ---------------------- */

  useEffect(() => {
    if ((showTrees === 'quadtree' || showTrees === 'both') && !quadtree) loadTree('quadtree')
    if ((showTrees === 'rtree' || showTrees === 'both') && !rtree) loadTree('rtree')
  }, [showTrees, quadtree, rtree, loadTree])

  const quadMaxDepth = quadtree?.max_depth_present ?? 0
  const rtreeMaxDepth = useMemo(
    () => (rtree?.nodes?.length ? Math.max(...rtree.nodes.map((n) => n.level)) : 0),
    [rtree],
  )

  // Start at a depth that shows structure without turning the canvas grey.
  useEffect(() => {
    if (quadtree && quadDepth > quadMaxDepth) setQuadDepth(Math.min(3, quadMaxDepth))
  }, [quadtree, quadMaxDepth, quadDepth])
  useEffect(() => {
    if (rtree && rtreeDepth > rtreeMaxDepth) setRtreeDepth(rtreeMaxDepth)
  }, [rtree, rtreeMaxDepth, rtreeDepth])

  // Depth filtering is a RENDER choice over the backend's own node list.
  const quadNodes = useMemo(
    () => (quadtree ? quadtree.nodes.filter((n) => n.depth <= quadDepth) : []),
    [quadtree, quadDepth],
  )
  const rtreeNodes = useMemo(
    () => (rtree ? rtree.nodes.filter((n) => n.level <= rtreeDepth) : []),
    [rtree, rtreeDepth],
  )
  // The canvas renders every node with depth <= selected, so the label reports
  // the cumulative count — otherwise "depth 9 (44 nodes)" looks like the tree
  // shrank when in fact it is only the deepest level.
  const nodesAtDepth = useCallback(
    (nodes, key, depth) => nodes.reduce((total, n) => total + (n[key] <= depth ? 1 : 0), 0),
    [],
  )

  /**
   * Camera bounds for "fit tree". This is a union of two view rectangles so the
   * camera can frame them — it is NOT a data MBR and nothing is indexed by it.
   */
  const treeBounds = useMemo(() => {
    const boxes = []
    if ((showTrees === 'quadtree' || showTrees === 'both') && quadtree?.root) boxes.push(quadtree.root)
    if ((showTrees === 'rtree' || showTrees === 'both') && rtree?.root) boxes.push(rtree.root)
    if (!boxes.length) return null
    return boxes.reduce((acc, box) => ({
      min_x: Math.min(acc.min_x, box.min_x),
      min_y: Math.min(acc.min_y, box.min_y),
      max_x: Math.max(acc.max_x, box.max_x),
      max_y: Math.max(acc.max_y, box.max_y),
    }))
  }, [showTrees, quadtree, rtree])

  /* --------------------------- canvas events --------------------------- */

  const canvasMode = mode === 'range' ? 'draw-range' : mode === 'route' ? 'draw-route' : 'pick-point'

  const handlePickPoint = useCallback(
    ({ x_km, y_km }) => {
      const latLon = toLatLon(projection, x_km, y_km)
      if (!latLon) return
      setQueryPoint({ ...latLon, x_km, y_km })
    },
    [projection],
  )

  const handleRangeBox = useCallback((box) => setRangeBox(box), [])

  const handleRoutePoint = useCallback(
    ({ x_km, y_km }) => {
      const latLon = toLatLon(projection, x_km, y_km)
      if (!latLon) return
      setRoute((current) => (current.length >= 50 ? current : [...current, { ...latLon, x_km, y_km }]))
    },
    [projection],
  )

  /* -------------------- "SAME QUERY" fairness check --------------------- */

  const round = (value) => (value == null ? null : Math.round(value * 1e6) / 1e6)
  const querySignature = useMemo(
    () =>
      JSON.stringify({
        mode,
        k,
        radiusKm,
        bufferKm,
        category,
        point: queryPoint ? [round(queryPoint.latitude), round(queryPoint.longitude)] : null,
        box: rangeBox ? [rangeBox.minX, rangeBox.minY, rangeBox.maxX, rangeBox.maxY].map(round) : null,
        route: route.map((p) => [round(p.latitude), round(p.longitude)]),
      }),
    [mode, k, radiusKm, bufferKm, category, queryPoint, rangeBox, route],
  )
  const sameQuery = Boolean(result) && querySignature === lastRunSignature

  /* ------------------------------- query -------------------------------- */

  const runQuery = useCallback(async () => {
    setRunning(true)
    setQueryError(null)
    try {
      let payload = null
      const categoryArg = category || null

      if ((mode === 'nearest' || mode === 'point') && queryPoint) {
        if (!isWithinServiceArea(queryPoint.latitude, queryPoint.longitude)) {
          setResult(null)
          setQueryError(outOfAreaError('The query point'))
          setRunning(false)
          return
        }
      }
      if (mode === 'range' && rangeBox && projection) {
        const sw = toLatLon(projection, rangeBox.minX, rangeBox.minY)
        const ne = toLatLon(projection, rangeBox.maxX, rangeBox.maxY)
        if (!isWithinServiceArea(sw.latitude, sw.longitude) || !isWithinServiceArea(ne.latitude, ne.longitude)) {
          setResult(null)
          setQueryError(outOfAreaError('The query window'))
          setRunning(false)
          return
        }
      }

      if (mode === 'nearest' && queryPoint) {
        payload = await searchNearest({
          latitude: queryPoint.latitude,
          longitude: queryPoint.longitude,
          k,
          category: categoryArg,
          index,
          trace: withTrace,
        })
      } else if (mode === 'point' && queryPoint) {
        payload = await searchPoint({
          latitude: queryPoint.latitude,
          longitude: queryPoint.longitude,
          radiusKm,
          category: categoryArg,
          index,
        })
      } else if (mode === 'range' && rangeBox && projection) {
        const southWest = toLatLon(projection, rangeBox.minX, rangeBox.minY)
        const northEast = toLatLon(projection, rangeBox.maxX, rangeBox.maxY)
        payload = await searchRange({
          minLat: southWest.latitude,
          minLon: southWest.longitude,
          maxLat: northEast.latitude,
          maxLon: northEast.longitude,
          category: categoryArg,
          index,
          trace: withTrace,
        })
      } else if (mode === 'route' && route.length >= 2) {
        payload = await searchRoute({
          route: route.map((point) => ({ lat: point.latitude, lon: point.longitude })),
          bufferKm,
          category: categoryArg,
          index,
        })
      }
      setResult(payload)
      setSelectedId(null)
      setPlayback({ index: -1, sequence: null })
      setLastRunSignature(querySignature)
    } catch (err) {
      setResult(null)
      setQueryError(err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err?.message ?? err)))
    } finally {
      setRunning(false)
    }
  }, [mode, queryPoint, k, category, index, withTrace, radiusKm, rangeBox, projection, route, bufferKm, querySignature])

  const resetAll = () => {
    setResult(null)
    setQueryError(null)
    setRangeBox(null)
    setRoute([])
    setSelectedId(null)
    setSelectedNode(null)
    setPlayback({ index: -1, sequence: null })
  }

  /* ------------------------------ derived ------------------------------- */

  const results = result?.results ?? []
  const trace = result?.trace ?? null

  // During playback only the nodes revealed so far are highlighted; with no
  // playback running, the whole trace is shown at once.
  const revealedIds = useMemo(() => {
    if (playback.index < 0 || !playback.sequence) return null
    return new Set(playback.sequence.slice(0, playback.index + 1).map((step) => step.id))
  }, [playback])
  const currentTraceId =
    playback.index >= 0 && playback.sequence ? playback.sequence[playback.index].id : null
  const visitedIds = useMemo(() => new Set(trace?.visited_nodes ?? []), [trace])
  const prunedIds = useMemo(() => new Set(trace?.pruned_nodes ?? []), [trace])

  const inspectorTarget = selectedNode ?? hoveredNode

  const summary = useMemo(() => {
    if (!result) {
      return `Canvas showing ${pois.length} Chennai points of interest on a local planar grid in kilometres.`
    }
    const names = results.slice(0, 5).map((poi) => poi.name).join(', ')
    const head = `${result.index_label} answered a ${result.query_type} query with ${result.count} result${result.count === 1 ? '' : 's'}.`
    const tail = results.length ? ` Nearest: ${names}${results.length > 5 ? '…' : ''}.` : ''
    const tracePart =
      result.points_examined != null
        ? ` It examined ${result.points_examined} of ${result.total_points} points, visited ${result.nodes_visited} nodes and pruned ${result.nodes_pruned}.`
        : ' No trace data for this query.'
    return head + tail + tracePart
  }, [result, results, pois.length])

  /* -------------------------------- view -------------------------------- */

  if (loading && !pois.length) return <LoadingState label="Loading the Chennai POI layer…" />
  if (error) return <ErrorState error={error} onRetry={refresh} />

  return (
    <div className="explorer">
      {/* ---------------------------- LEFT ---------------------------- */}
      <div className="explorer__col explorer__col--controls">
        <Card title="Query">
          <QueryControls
            mode={mode}
            onModeChange={setMode}
            index={index}
            onIndexChange={setIndex}
            category={category}
            onCategoryChange={setCategory}
            categories={categories}
            k={k}
            onKChange={setK}
            radiusKm={radiusKm}
            onRadiusChange={setRadiusKm}
            bufferKm={bufferKm}
            onBufferKmChange={setBufferKm}
            queryPoint={queryPoint}
            onQueryPointChange={({ latitude, longitude }) => {
              if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return
              const xy = projection
                ? {
                  x_km: (longitude - projection.lon0) * projection.kmPerDegLon,
                  y_km: (latitude - projection.lat0) * projection.kmPerDegLat,
                }
                : { x_km: 0, y_km: 0 }
              setQueryPoint({ latitude, longitude, ...xy })
            }}
            rangeBox={rangeBox}
            route={route}
            onClearRoute={() => setRoute([])}
            withTrace={withTrace}
            onTraceChange={setWithTrace}
            onRun={runQuery}
            onReset={resetAll}
            running={running}
          />
        </Card>

        <Card title="Structure visualisation">
          {treeError ? (
            <ErrorState error={treeError} onRetry={() => loadTree(showTrees === 'rtree' ? 'rtree' : 'quadtree')} />
          ) : (
            <>
              <TreeLayerControls
                showTrees={showTrees}
                onShowTreesChange={setShowTrees}
                quadDepth={quadDepth}
                onQuadDepthChange={setQuadDepth}
                quadMaxDepth={quadMaxDepth}
                quadNodesAtDepth={nodesAtDepth(quadtree?.nodes ?? [], 'depth', quadDepth)}
                rtreeDepth={rtreeDepth}
                onRtreeDepthChange={setRtreeDepth}
                rtreeMaxDepth={rtreeMaxDepth}
                rtreeNodesAtDepth={nodesAtDepth(rtree?.nodes ?? [], 'level', rtreeDepth)}
                showLabels={showLabels}
                onShowLabelsChange={setShowLabels}
                showCounts={showCounts}
                onShowCountsChange={setShowCounts}
                onFitTree={() => canvasRef.current?.fitTree()}
                quadStats={quadtree?.stats}
                rtreeStats={rtree?.stats}
                loading={Boolean(treeLoading)}
              />
              {showTrees !== 'none' && <StructureNotes which={showTrees === 'both' ? 'quadtree' : showTrees} />}
              {showTrees === 'rtree' && <StructureNotes which="rtree" />}
            </>
          )}
        </Card>

        <Card title="Layers">
          <LayerPanel
            categories={categories}
            visible={visible}
            onToggleCategory={(key) =>
              setVisible((current) => {
                const next = new Set(current)
                if (next.has(key)) next.delete(key)
                else next.add(key)
                return next
              })
            }
            onShowAll={() => setVisible(new Set(categories.map((c) => c.key)))}
            onHideAll={() => setVisible(new Set())}
          />
        </Card>

        <Card title="Dynamic Insertion">
          <DynamicInsert
            categories={categories}
            onInserted={(poi) => {
              addLocalPoi(poi)
              refreshTrees()
            }}
            onRefresh={refresh}
          />
        </Card>
      </div>

      {/* ---------------------------- CENTRE --------------------------- */}
      <div className="explorer__col explorer__col--canvas">
        <Card
          title="Spatial view"
          actions={
            <div className="row">
              <button type="button" className="btn btn--sm" onClick={() => canvasRef.current?.zoomBy(1.25)}>
                +
              </button>
              <button type="button" className="btn btn--sm" onClick={() => canvasRef.current?.zoomBy(0.8)}>
                −
              </button>
              <button type="button" className="btn btn--sm" onClick={() => canvasRef.current?.fit()}>
                Fit to city
              </button>
            </div>
          }
        >
          <SpatialCanvas
            ref={canvasRef}
            pois={pois}
            categoryMap={categoryMap}
            visibleCategories={visible}
            results={results}
            queryPoint={mode === 'nearest' || mode === 'point' ? queryPoint : null}
            radiusKm={mode === 'point' ? radiusKm : 0}
            rangeBox={mode === 'range' ? rangeBox : null}
            route={route}
            bufferKm={bufferKm}
            showTrees={showTrees}
            quadNodes={quadNodes}
            rtreeNodes={rtreeNodes}
            visitedIds={visitedIds}
            prunedIds={prunedIds}
            revealedIds={revealedIds}
            currentTraceId={currentTraceId}
            showLabels={showLabels}
            showCounts={showCounts}
            treeBounds={treeBounds}
            mode={canvasMode}
            onPickPoint={handlePickPoint}
            onRangeBox={handleRangeBox}
            onRoutePoint={handleRoutePoint}
            onSelectPoi={(poi) => setSelectedId(poi.id)}
            onHoverNode={setHoveredNode}
            onSelectNode={setSelectedNode}
            summary={summary}
          />
          <div className="canvas-legend">
            <span className="canvas-legend__hint">
              {canvasMode === 'draw-range'
                ? 'Drag to draw the query window.'
                : canvasMode === 'draw-route'
                  ? 'Click to add waypoints.'
                  : 'Click to move the query point. Drag to pan, scroll to zoom.'}
            </span>
            <div className="row">
              {showTrees !== 'none' && (
                <span className="legend-key">
                  <i className="legend-swatch legend-swatch--visited" /> visited
                  <i className="legend-swatch legend-swatch--pruned" /> pruned
                  <i className="legend-swatch legend-swatch--untouched" /> untouched
                </span>
              )}
              {projectionError != null && (
                <span className="canvas-legend__meta mono" title="Worst disagreement between the canvas projection and the coordinates the backend reports">
                  Δ {projectionError < 1 ? '<1 m' : `${projectionError.toFixed(1)} m`}
                </span>
              )}
            </div>
          </div>
        </Card>
      </div>

      {/* ---------------------------- RIGHT ---------------------------- */}
      <div className="explorer__col explorer__col--results">
        <Card
          title="Query performance"
          actions={
            result ? (
              <Badge tone={sameQuery ? 'success' : 'warning'}>
                {sameQuery ? 'SAME QUERY' : 'Parameters changed'}
              </Badge>
            ) : null
          }
        >
          <MetricsPanel result={result} />
        </Card>

        <Card title="QueryTrace">
          <div className="stack">
            <TracePanel result={result} />
            <TracePlayer
              trace={trace}
              enabled={Boolean(trace) && (trace.visited_nodes?.length > 0 || trace.pruned_nodes?.length > 0)}
              onStep={(playbackIndex, sequence) => setPlayback({ index: playbackIndex, sequence })}
              onReset={() => setPlayback({ index: -1, sequence: null })}
            />
          </div>
        </Card>

        <Card title="Node inspector">
          <NodeInspector selection={inspectorTarget} trace={trace} hasTrace={Boolean(trace)} />
        </Card>

        <Card title="Results" className="card--grow">
          {queryError ? (
            <ErrorState error={queryError} onRetry={runQuery} />
          ) : (
            <ResultsPanel
              results={results}
              queryType={result?.query_type}
              indexLabel={result?.index_label}
              count={result?.count ?? 0}
              categoryMap={categoryMap}
              selectedId={selectedId}
              onSelect={(poi) => setSelectedId(poi.id)}
              hasRun={Boolean(result)}
            />
          )}
        </Card>
      </div>
    </div>
  )
}
