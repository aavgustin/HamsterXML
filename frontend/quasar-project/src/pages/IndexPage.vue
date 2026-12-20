
<template>
  <q-page padding>
    <div class="q-mb-lg">
      <q-file
        v-model="selectedFile"
        outlined
        accept=".docx"
        label="Select Word document"
        clearable
        max-file-size="20971520"
      >
        <template #prepend>
          <q-icon name="attach_file" />
        </template>
      </q-file>

      <q-btn
        class="q-mt-sm"
        color="primary"
        label="Process document"
        icon="upload_file"
        :disable="!selectedFile || processing"
        :loading="processing"
        @click="processDocument"
      />
    </div>

    <div v-if="blocks.length">
      <div class="text-h6 q-mb-md">Extracted paragraphs</div>

      <q-list bordered separator>
        <q-item
          v-for="(block, index) in blocks"
          :key="block.id"
          class="q-py-md"
        >
          <q-item-section>
            <div class="text-caption text-grey-7 q-mb-xs">
              Paragraph {{ index + 1 }}
            </div>

            <q-input
              v-model="block.edited_text"
              type="textarea"
              autogrow
              borderless
              dense
              :disable="block.is_deleted"
              @update:model-value="updateBlock(block)"
            />

            <q-select
              v-model="block.category"
              :options="categoryOptions"
              emit-value
              map-options
              outlined
              dense
              label="Category"
              class="q-mt-sm"
              :disable="block.is_deleted"
              @update:model-value="updateBlock(block)"
            />
          </q-item-section>

          <q-item-section side top>
            <q-btn
              v-if="!block.is_deleted"
              flat
              round
              dense
              color="negative"
              icon="delete"
              aria-label="Delete paragraph"
              @click="deleteBlock(block)"
            />

            <q-btn
              v-else
              flat
              round
              dense
              color="primary"
              icon="restore"
              aria-label="Restore paragraph"
              @click="restoreBlock(block)"
            />
          </q-item-section>
        </q-item>
      </q-list>
    </div>
  </q-page>
</template>

<script setup>
import { ref, onBeforeUnmount } from 'vue'
import { useQuasar } from 'quasar'
const reviewCategories = [
  { label: 'Article title', value: 'article_title' },
  { label: 'Author', value: 'author' },
  { label: 'Affiliation', value: 'affiliation' },
  { label: 'Abstract heading', value: 'abstract_heading' },
  { label: 'Abstract text', value: 'abstract_text' },
  { label: 'Keywords', value: 'keywords' },
  { label: 'Section heading', value: 'section_heading' },
  { label: 'References heading', value: 'references_heading' },
  { label: 'Reference', value: 'reference' },
  { label: 'Figure', value: 'figure' },
  { label: 'Table', value: 'table' },
  { label: 'Editorial date', value: 'editorial_date' },
  { label: 'List', value: 'list' },
  { label: 'Translated article title', value: 'translated_article_title' },
  { label: 'Translated abstract heading', value: 'translated_abstract_heading' },
  { label: 'Translated abstract', value: 'translated_abstract' },
  { label: 'Translated keywords', value: 'translated_keywords' },
  { label: 'Translated author', value: 'translated_author' },
  { label: 'Translated affiliation', value: 'translated_affiliation' },
  { label: 'Metadata table', value: 'metadata_table' },
  { label: 'Other', value: 'other' },
]

const $q = useQuasar()

const API_URL = 'http://127.0.0.1:8000'

const selectedFile = ref(null)
const processing = ref(false)
const blocks = ref([])

const categoryOptions = reviewCategories

let saveTimer = null

async function processDocument() {
  if (!selectedFile.value) {
    return
  }

  processing.value = true
  blocks.value = []

  const formData = new FormData()
  formData.append('file', selectedFile.value)

  try {
    const response = await fetch(
      `${API_URL}/api/documents/process`,
      {
        method: 'POST',
        body: formData,
      },
    )

    const data = await response.json()

    if (!response.ok) {
      throw new Error(data.detail || 'Document processing failed.')
    }

    blocks.value = data.blocks

    $q.notify({
      type: 'positive',
      message: 'Document processed successfully.',
    })
  } catch (error) {
    $q.notify({
      type: 'negative',
      message: error.message || 'Unable to connect to the backend.',
    })
  } finally {
    processing.value = false
  }
}

function updateBlock(block) {
  block.is_modified =
    block.edited_text !== block.original_text ||
    block.category !== block.original_category ||
    block.is_deleted

  scheduleSave()
}

function deleteBlock(block) {
  block.is_deleted = true
  updateBlock(block)
}

function restoreBlock(block) {
  block.is_deleted = false
  updateBlock(block)
}

function scheduleSave() {
  if (saveTimer) {
    clearTimeout(saveTimer)
  }

  saveTimer = setTimeout(saveReview, 700)
}

async function saveReview() {
  if (!blocks.value.length) {
    return
  }

  const payload = {
    blocks: blocks.value.map((block) => ({
      id: block.id,
      edited_text: block.edited_text,
      category: block.category,
      is_deleted: block.is_deleted,
    })),
  }

  try {
    const response = await fetch(
      `${API_URL}/api/documents/review`,
      {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(payload),
      },
    )

    const data = await response.json()

    if (!response.ok) {
      throw new Error(data.detail || 'Unable to save changes.')
    }
  } catch (error) {
    $q.notify({
      type: 'negative',
      message: error.message || 'Unable to save changes.',
    })
  }
}

onBeforeUnmount(() => {
  if (saveTimer) {
    clearTimeout(saveTimer)
  }
})
</script>
