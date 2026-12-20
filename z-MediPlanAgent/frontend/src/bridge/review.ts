import type { ReviewEvent, ReviewScope, ReviewScene } from '../contracts/review'

// Call only after validating the host source and the message schema.
export function currentReview(scope: ReviewScope, event: ReviewEvent, pending?: string) {
  if (event.turnId !== scope.turnId || event.taskId !== scope.taskId ||
      event.documentId !== scope.documentId || event.redlineId !== scope.redlineId ||
      event.setbackId !== scope.setbackId) return false
  if (event.type === 'review-snapshot') {
    return event.revision > scope.revision && event.scene.sceneId === event.sceneId
  }
  return event.sceneId === scope.sceneId && event.revision === scope.revision &&
    (event.type !== 'review-receipt' || event.attemptId === pending)
}

export function relatedIssues(scene: ReviewScene, rooms: string[], routes: string[]) {
  return scene.issues.filter(i => i.roomIds.some(k => rooms.includes(k)) ||
    i.routeIds.some(k => routes.includes(k)))
}
