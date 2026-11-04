(() => {
        const canvas = document.getElementById('auth-gradient-canvas');
        const vertexNode = document.getElementById('auth-gradient-vertex');
        const fragmentNode = document.getElementById('auth-gradient-fragment');
        if (!canvas || !vertexNode || !fragmentNode) return;

        let gl;
        let program;
        let vertexShader;
        let fragmentShader;
        let buffer;
        let frame = 0;
        let resizeObserver;
        let disposed = false;
        const startedAt = performance.now();
        const root = document.documentElement;
        const page = document.body;
        const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)');
        const settings = { proportion: 56, scale: .36, speed: 8,
          distortion: 12, swirl: 30, swirlIterations: 6, softness: 100, shapeSize: 52 };
        const palettes = {
          light: { colors: ['#D5DAE1', '#8497AD', '#EEF1F5'], shape: 0, rotation: 42, offset: 40 },
          dark: { colors: ['#090D13', '#171F29', '#45566B'], shape: 2, rotation: -22, offset: 160 }
        };
        const colorUniform = hex => [
          parseInt(hex.slice(1, 3), 16) / 255,
          parseInt(hex.slice(3, 5), 16) / 255,
          parseInt(hex.slice(5, 7), 16) / 255,
          1
        ];
        const themePalette = () => palettes[root.getAttribute('data-theme') === 'light' ? 'light' : 'dark'];

        const fallback = () => {
          if (frame) cancelAnimationFrame(frame);
          frame = 0;
          canvas.hidden = true;
          page.classList.remove('has-live-gradient');
        };

        try {
          gl = canvas.getContext('webgl2', { alpha: true, antialias: true, premultipliedAlpha: true });
          if (!gl) { fallback(); return; }

          const compile = (type, source) => {
            const shader = gl.createShader(type);
            if (!shader) throw new Error('Unable to create gradient shader');
            gl.shaderSource(shader, source);
            gl.compileShader(shader);
            if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
              const detail = gl.getShaderInfoLog(shader) || 'Shader compilation failed';
              gl.deleteShader(shader);
              throw new Error(detail);
            }
            return shader;
          };
          vertexShader = compile(gl.VERTEX_SHADER, vertexNode.textContent);
          fragmentShader = compile(gl.FRAGMENT_SHADER, fragmentNode.textContent);
          program = gl.createProgram();
          if (!program) throw new Error('Unable to create gradient program');
          gl.attachShader(program, vertexShader);
          gl.attachShader(program, fragmentShader);
          gl.linkProgram(program);
          if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
            throw new Error(gl.getProgramInfoLog(program) || 'Gradient program linking failed');
          }
          gl.useProgram(program);

          buffer = gl.createBuffer();
          if (!buffer) throw new Error('Unable to create gradient buffer');
          gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
          gl.bufferData(gl.ARRAY_BUFFER,
            new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
          const position = gl.getAttribLocation(program, 'a_position');
          gl.enableVertexAttribArray(position);
          gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);

          const uniform = name => gl.getUniformLocation(program, name);
          const uniforms = {
            time: uniform('u_time'), resolution: uniform('u_resolution'), pixelRatio: uniform('u_pixelRatio'),
            scale: uniform('u_scale'), rotation: uniform('u_rotation'), color1: uniform('u_color1'),
            color2: uniform('u_color2'), color3: uniform('u_color3'), proportion: uniform('u_proportion'),
            softness: uniform('u_softness'), shape: uniform('u_shape'), shapeScale: uniform('u_shapeScale'),
            distortion: uniform('u_distortion'), swirl: uniform('u_swirl'), iterations: uniform('u_swirlIterations')
          };

          const resize = () => {
            const rect = canvas.parentElement.getBoundingClientRect();
            const pixelRatio = Math.min(window.devicePixelRatio || 1, 1.75);
            canvas.width = Math.max(1, Math.round(rect.width * pixelRatio));
            canvas.height = Math.max(1, Math.round(rect.height * pixelRatio));
            gl.viewport(0, 0, canvas.width, canvas.height);
            draw(performance.now());
          };
          const draw = now => {
            if (disposed || !gl || !canvas.width || !canvas.height) return;
            const palette = themePalette();
            const elapsed = (now - startedAt) / 1000;
            gl.uniform1f(uniforms.time, elapsed * (settings.speed / 100 * 5) + palette.offset * 0.01);
            gl.uniform2f(uniforms.resolution, canvas.width, canvas.height);
            gl.uniform1f(uniforms.pixelRatio, Math.min(window.devicePixelRatio || 1, 1.75));
            gl.uniform1f(uniforms.scale, settings.scale);
            gl.uniform1f(uniforms.rotation, palette.rotation * Math.PI / 180);
            gl.uniform4fv(uniforms.color1, colorUniform(palette.colors[0]));
            gl.uniform4fv(uniforms.color2, colorUniform(palette.colors[1]));
            gl.uniform4fv(uniforms.color3, colorUniform(palette.colors[2]));
            gl.uniform1f(uniforms.proportion, settings.proportion / 100);
            gl.uniform1f(uniforms.softness, settings.softness / 100);
            gl.uniform1f(uniforms.shape, palette.shape);
            gl.uniform1f(uniforms.shapeScale, settings.shapeSize / 100);
            gl.uniform1f(uniforms.distortion, settings.distortion / 50);
            gl.uniform1f(uniforms.swirl, settings.swirl / 100);
            gl.uniform1f(uniforms.iterations, settings.swirl === 0 ? 0 : settings.swirlIterations);
            gl.drawArrays(gl.TRIANGLES, 0, 6);
          };
          const animate = now => {
            frame = 0;
            draw(now);
            if (!disposed && !motionPreference.matches && !document.hidden) {
              frame = requestAnimationFrame(animate);
            }
          };
          const schedule = () => {
            if (frame) cancelAnimationFrame(frame);
            frame = 0;
            if (motionPreference.matches || document.hidden) draw(performance.now());
            else frame = requestAnimationFrame(animate);
          };

          canvas.hidden = false;
          page.classList.add('has-live-gradient');
          if ('ResizeObserver' in window) {
            resizeObserver = new ResizeObserver(resize);
            resizeObserver.observe(canvas.parentElement);
          } else {
            window.addEventListener('resize', resize);
          }
          resize();
          schedule();

          const themeObserver = new MutationObserver(() => draw(performance.now()));
          themeObserver.observe(root, { attributes: true, attributeFilter: ['data-theme'] });
          const onMotionChange = () => schedule();
          if (motionPreference.addEventListener) motionPreference.addEventListener('change', onMotionChange);
          else motionPreference.addListener(onMotionChange);
          document.addEventListener('visibilitychange', schedule);
          canvas.addEventListener('webglcontextlost', event => {
            event.preventDefault();
            fallback();
          });
          window.addEventListener('pagehide', () => {
            disposed = true;
            fallback();
            resizeObserver?.disconnect();
            themeObserver.disconnect();
            if (motionPreference.removeEventListener) motionPreference.removeEventListener('change', onMotionChange);
            else motionPreference.removeListener(onMotionChange);
            document.removeEventListener('visibilitychange', schedule);
            window.removeEventListener('resize', resize);
            if (program) gl.deleteProgram(program);
            if (vertexShader) gl.deleteShader(vertexShader);
            if (fragmentShader) gl.deleteShader(fragmentShader);
            if (buffer) gl.deleteBuffer(buffer);
          }, { once: true });
        } catch (error) {
          console.warn('Auth background gradient unavailable; using static palette fallback.', error);
          fallback();
        }
      })();