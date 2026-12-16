import { LessonPacksApi } from '../api/lessonPacks';

/** Save the kept file byte for byte, under its pack id. */
export async function savePackFile(id: string) {
  const url = URL.createObjectURL(await LessonPacksApi.file(id));
  try {
    const link = document.createElement('a');
    link.href = url;
    link.download = `${id}.json`;
    document.body.append(link);
    try { link.click(); } finally { link.remove(); }
  } finally {
    URL.revokeObjectURL(url);
  }
}
